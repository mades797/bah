"""
BAH audio controller module
"""
import threading
from dataclasses import dataclass
from enum import Enum
import json
import os
import queue
import subprocess
import time

import gpiozero
import vlc

# noinspection PyUnresolvedReferences
from display_controller import SSD1306
from bah.exceptions import BAHException
from bah.bah_logging import setup_logger

logger = setup_logger('bah-audio-controller')

ASOUND_CONF_HEADPHONES = 'asound_hp.state'
ASOUND_CONF_SPEAKER = 'asound_spk.state'


class EventType(Enum):
    """
    Event type enumeration
    """
    END_OF_MEDIA = 0
    PLAY_PAUSE_BUTTON = 1
    RIGHT_BUTTON = 2
    LEFT_BUTTON = 3
    UP_BUTTON = 4
    DOWN_BUTTON = 5
    EXIT = 6


class AudioControllerException(BAHException):
    """
    AudioController exception
    """


class AudioControllerState(Enum):
    """
    Audio controller states enum
    """
    IDLE = 0
    PLAYING = 1
    PAUSED = 2


@dataclass
class Media:
    """
    Class used to model a media
    """
    title: str
    filename: str


class AudioController:
    """
    Audio controller class
    """
    min_volume = 0
    max_volume = 10
    volume_step = 1

    local_data_dir = '/data'
    local_data_file = os.path.join(local_data_dir, 'media.json')

    def __init__(self, display_controller: SSD1306 = None):
        self._display_controller = display_controller or SSD1306()
        self._media_list: list[Media] = []
        self._vlc_media_list: vlc.MediaList
        # self._current_media_index = 0
        self._current_state = AudioControllerState.IDLE
        self._vlc_player = vlc.MediaPlayer()
        self._vlc_instance = self._vlc_player.get_instance()
        self._list_player = self._vlc_instance.media_list_player_new()
        self._list_player.set_media_player(self._vlc_player)
        self._read_media_list()
        self.event_queue: queue.Queue[EventType] = queue.Queue()
        self.navigation_queue: queue.Queue[EventType] = queue.Queue()
        self._headphone_plug: gpiozero.Button | None = None
        self._headphones_plugged = False
        self._headphone_detect_thread: threading.Thread | None = None
        self._headphone_events_queue: queue.Queue = queue.Queue()
        self._target_media_index = 0
        logger.debug('End of media controller initialization.')

    def register_headphone_button(self, button: gpiozero.Button) -> None:
        """
        Register a headphone button to detect if a headphone plug is connected

        :param button:
        :return:
        """
        button.when_pressed = self.handle_headphone_plug
        button.when_released = self.handle_headphone_plug
        self._headphone_plug = button
        self._configure_audio_output()

    @property
    def _current_media_index(self) -> int:
        if self.is_idle:
            return 0
        player = self._list_player.get_media_player()
        return self._vlc_media_list.index_of_item(player.get_media())

    @property
    def current_media(self) -> Media:
        """
        Returns current media instance

        :return:
        """
        return self._media_list[self._current_media_index]

    @property
    def target_media(self) -> Media:
        """
        Returns target media instance

        :return:
        """
        return self._media_list[self._target_media_index]

    @property
    def current_volume(self) -> int:
        """
        Returns the current volume

        :return:
        """
        vol = self._vlc_player.audio_get_volume()
        logger.debug('Current volume: %s', vol)
        return int(vol / 10)

    @property
    def media_files(self) -> list[str]:
        """
        Get the list of files corresponding to the media list

        :return: List of file names
        """
        return [media.filename for media in self._media_list]

    @property
    def media_list(self) -> list[Media]:
        """
        Get the media list

        :return: media list
        """
        return self._media_list

    @media_list.setter
    def media_list(self, new_media: list[Media]) -> None:
        self._media_list = new_media

    def _read_media_list(self) -> None:
        """
        Read the media list from a file

        :return:
        """
        try:
            logger.debug('Trying to read local media list in %s', self.local_data_file)
            with open(self.local_data_file, 'r', encoding='utf-8') as json_file:
                # TODO: Check that files exist
                # TODO: Check that file is valid
                self.media_list = [Media(**media) for media in json.loads(json_file.read())['media']]
                logger.debug('Successfully read local media list')
            self._vlc_media_list = self._vlc_instance.media_list_new()
            for media in self.media_list:
                self._vlc_media_list.add_media(
                    self._vlc_instance.media_new(os.path.join(self.local_data_dir, media.filename))
                )
            self._list_player.set_media_list(self._vlc_media_list)
        except FileNotFoundError:
            logger.warning('Could not read local media data file')

    @property
    def is_idle(self) -> bool:
        """
        Check if media is currently idle

        :return:
        """
        return self._current_state == AudioControllerState.IDLE

    @property
    def is_paused(self) -> bool:
        """
        Check if current media is paused

        :return:
        """
        return self._current_state == AudioControllerState.PAUSED

    @property
    def is_playing(self) -> bool:
        """
        Determine if media is currently playing

        :return:
        """
        return self._current_state == AudioControllerState.PLAYING

    def _display_current_media(self) -> None:
        logger.debug('Start of _display_current_media. Current media index: %d', self._current_media_index)
        self._display_controller.set_main_text(f'{self._current_media_index + 1}: {self.current_media.title}')
        self._display_controller.update()

    def _display_target_media(self) -> None:
        logger.debug('Start of _display_target_media. Target media index: %d', self._target_media_index)
        self._display_controller.set_main_text(f'{self._target_media_index + 1}: {self.target_media.title}')
        self._display_controller.update()

    def _transition_to_playing(self) -> None:
        self._current_state = AudioControllerState.PLAYING
        self._display_controller.set_top_text('Lecture')
        self._display_current_media()

    def _transition_to_pause(self) -> None:
        self._current_state = AudioControllerState.PAUSED
        self._display_controller.set_top_text('Pause')
        self._display_controller.update()

    def rewind(self, seconds: int) -> None:
        """
        Rewind the current media to a previous point by the given number of seconds.

        :param seconds:
        :return:
        """
        current_time = self._vlc_player.get_time()
        self._vlc_player.set_time(current_time - (seconds * 1000))

    def run(self) -> None:
        """
        Run the audio controller

        :return:
        """
        while True:
            try:
                # Handle navigation queue first
                nav_action: object = self.navigation_queue.get(timeout=0.5)
                if nav_action == EventType.RIGHT_BUTTON:
                    self.play_next()
                elif nav_action == EventType.LEFT_BUTTON:
                    self.play_previous()
                else:
                    # TODO: handle error
                    pass
                continue
            except queue.Empty:
                self._reset_target_media()
            try:
                action: object = self.event_queue.get(timeout=0.5)
                logger.debug('Action from queue: %s', action)
                if action == EventType.PLAY_PAUSE_BUTTON:
                    self.play_pause()
                elif action == EventType.DOWN_BUTTON:
                    self._volume_down()
                elif action == EventType.UP_BUTTON:
                    self._volume_up()
                elif action == EventType.EXIT:
                    break
                else:
                    logger.error('Unknown action: %s', action)
            except queue.Empty:
                continue

    def handle_play_button(self) -> None:
        """
        Handle play button press

        :return:
        """
        logger.debug('Handling play button press')
        self.event_queue.put(EventType.PLAY_PAUSE_BUTTON)

    def play_pause(self) -> None:
        """
        Play or pause the current media

        :return:
        """
        if self.is_idle:
            self._list_player.play()
            self._transition_to_playing()
        elif self.is_paused:
            self.rewind(2)
            self._list_player.play()
            self._transition_to_playing()
        else:
            self._list_player.pause()
            self._transition_to_pause()

    def handle_next_button(self) -> None:
        """
        Handle the next button push

        :return:
        """
        logger.debug('Handling next button press')
        self.navigation_queue.put(EventType.RIGHT_BUTTON)
        logger.debug('End of handle_next_button')

    def _increment_target_media_index(self) -> None:
        self._target_media_index += 1
        if self._target_media_index >= len(self.media_list):
            self._target_media_index = 0

    def _decrement_target_media_index(self) -> None:
        self._target_media_index -= 1
        if self._target_media_index < 0:
            self._target_media_index = len(self.media_list) - 1

    def play_next(self) -> None:
        """
        Play next media

        :return:
        """
        logger.debug('Start of AudioController.play_next')
        if not self.is_idle:
            self._increment_target_media_index()
        self._navigate()
        logger.debug('End of AudioController.play_next')

    def _reset_target_media(self) -> None:
        self._target_media_index = self._current_media_index

    def _navigate(self) -> None:
        """
        Play the next media

        :return:
        """
        logger.debug('Start of AudioController._navigate')
        logger.debug('Current media index: %d', self._current_media_index)
        logger.debug('Current media state: %s', self._current_state.name)

        # sleep to give time for additional events to enter the queue
        if self.is_idle:
            self._transition_to_playing()
        time.sleep(0.5)
        if self.navigation_queue.empty():
            logger.debug('Navigation queue empty. Playing target media')
            self._list_player.play_item_at_index(self._target_media_index)
            self._reset_target_media()
            self._display_current_media()
            if self.is_paused:
                logger.debug('Media is paused. Will put back in pause')
                logger.debug('Setting mute')
                self._vlc_player.audio_set_mute(True)
                timeout = time.time() + 2.0
                while self._list_player.get_state() != vlc.State.Playing:
                    time.sleep(0.01)
                    if time.time() < timeout:
                        # TODO: Handle error
                        pass
                logger.debug('Player is playing. Will set pause')
                self._list_player.pause()
                logger.debug('Setting media time to 0')
                self._vlc_player.set_time(0)
            logger.debug('Un-muting')
            self._vlc_player.audio_set_mute(False)
        else:
            logger.debug('Navigation queue not empty. Only displaying target media')
            self._vlc_player.audio_set_mute(True)
            self._display_target_media()
        logger.debug('End of AudioController._navigate')

    def handle_back_button(self) -> None:
        """
        Handle the back button push

        :return:
        """
        logger.debug('Handling back button press')
        self.navigation_queue.put(EventType.LEFT_BUTTON)

    def play_previous(self) -> None:
        """
        Play the previous media

        :return:
        """
        logger.debug('Start of AudioController.play_previous')
        logger.debug('Current media index: %d', self._current_media_index)
        self._decrement_target_media_index()
        self._navigate()
        logger.debug('End of AudioController.play_previous')

    def _configure_audio_output(self) -> None:
        # noinspection PyUnresolvedReferences
        if self._headphone_plug is not None and not self._headphone_plug.is_pressed:
            file = ASOUND_CONF_HEADPHONES
        else:
            file = ASOUND_CONF_SPEAKER
        # pylint: disable=R1732 (consider-using-with)
        subprocess.Popen(
            ['alsactl', 'restore', '--file', f'/var/lib/alsa/{file}'],
        )
        logger.info('Done running alsactl process. file: %s', file)

    def _headphone_detection(self) -> None:
        while True:
            try:
                self._headphone_events_queue.get(timeout=0.5)
            except queue.Empty:
                break
        self._configure_audio_output()
        logger.debug('End of _headphone_detection')

    def handle_headphone_plug(self) -> None:
        """
        Handle a change in status of the headphone plug. Plugging in or out of the headphone jack creates many
        events. We will put all events in a queue.

        :return:
        """
        if self._headphone_detect_thread is None or not self._headphone_detect_thread.is_alive():
            self._headphone_detect_thread = threading.Thread(target=self._headphone_detection)
            assert self._headphone_detect_thread is not None
            self._headphone_detect_thread.start()
        self._headphone_events_queue.put(None)

    def handle_up_button(self) -> None:
        """
        Handle the up button push

        :return:
        """
        logger.debug('Handling up button press')
        self.event_queue.put(EventType.UP_BUTTON)

    def handle_down_button(self) -> None:
        """
        Handle the down button push

        :return:
        """
        logger.debug('Handling down button press')
        self.event_queue.put(EventType.DOWN_BUTTON)

    def _set_volume(self, volume: int) -> None:
        self._vlc_player.audio_set_volume(volume * 10)

    def _volume_up(self) -> None:
        if self.current_volume < self.max_volume:
            self._set_volume(self.current_volume + self.volume_step)
        self._display_volume()

    def _volume_down(self) -> None:
        if self.current_volume > self.min_volume:
            self._set_volume(self.current_volume - self.volume_step)
        self._display_volume()

    def _display_volume(self) -> None:
        self._display_controller.set_top_text(f'Volume: {self.current_volume}')
        self._display_controller.update()
