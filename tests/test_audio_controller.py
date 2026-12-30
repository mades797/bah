# pylint: disable=W0212 (protected-access), R0904 (too-many-public-methods), R0903 (too-few-public-methods)
"""
Tests module
"""
import json
import queue
import sys
import threading
import time
from unittest import mock

import pytest
import vlc

sys.modules['display_controller'] = mock.MagicMock()
# pylint: disable-next=wrong-import-position
from bah.audio_controller import AudioController, AudioControllerState, EventType, Media  # noqa: E402


class FakeDisplayController:
    """Fake display controller class"""

    def __init__(self):
        self.top_text = ''
        self.main_text = ''
        self.update = mock.MagicMock()

    def set_top_text(self, value):  # pylint: disable=C0116 (missing-function-docstring)
        self.top_text = value

    def set_main_text(self, value):  # pylint: disable=C0116 (missing-function-docstring)
        self.main_text = value


@pytest.fixture(name='audio_controller')
def fixture_audio_controller() -> AudioController:
    """
    Fixture to create an AudioController instance

    :return: AudioController instance
    """
    # noinspection PyUnresolvedReferences
    with (mock.patch('bah.audio_controller.SSD1306'),
          mock.patch('bah.audio_controller.vlc.MediaPlayer'),
          mock.patch('bah.audio_controller.AudioController._read_media_list')):
        controller = AudioController(FakeDisplayController())
        controller.media_list = [Media(title=f'title-{i}', filename=f'filename-{i}') for i in range(10)]
        controller._vlc_media_list = mock.MagicMock()
        return controller


class TestAudioController:
    """
    test class for AudioController class
    """

    class TestMediaListRead:
        """
        Media list reading/parsing tests
        """

        @staticmethod
        @pytest.fixture
        def _audio_controller(audio_controller: AudioController, fake_data) -> AudioController:
            with mock.patch('builtins.open', mock.mock_open(read_data=json.dumps(fake_data))):
                audio_controller._read_media_list()
            return audio_controller

        @staticmethod
        def test_read_media_list(_audio_controller: AudioController):
            """
            Test that `_read_media_list` parses the media data file and populates `media_list`.

            Expected result: `media_list` contains the media entries from the file, in order, with matching
            titles and filenames
            """
            assert _audio_controller.media_list[0].title == 'title-1'
            assert _audio_controller.media_list[0].filename == 'filename-1'
            assert _audio_controller.media_list[1].title == 'title-2'
            assert _audio_controller.media_list[1].filename == 'filename-2'
            assert _audio_controller.media_list[2].title == 'title-3'
            assert _audio_controller.media_list[2].filename == 'filename-3'
            assert _audio_controller.media_list[3].title == 'title-4'
            assert _audio_controller.media_list[3].filename == 'filename-4'
            assert _audio_controller.media_list[4].title == 'title-5'
            assert _audio_controller.media_list[4].filename == 'filename-5'

        @staticmethod
        def test_media_files(_audio_controller: AudioController):
            """
            Test the `media_files` property after the media list has been read.

            Expected result: The list of media filenames is returned, in order
            """
            assert _audio_controller.media_files == [
                'filename-1',
                'filename-2',
                'filename-3',
                'filename-4',
                'filename-5',
            ]

        @staticmethod
        def test_read_media_list_no_file():
            """
            Test `_read_media_list` (called by the constructor) when the media data file does not exist.

            Expected result:
                - The file open is attempted once
                - `media_list` is not assigned
            """
            with (
                mock.patch.object(
                    AudioController,
                    'media_list',
                    new_callable=mock.PropertyMock
                ) as mock_media_list,
                mock.patch('builtins.open', mock.mock_open()) as mock_open
            ):
                mock_open.side_effect = FileNotFoundError
                AudioController(mock.Mock())
                mock_media_list.assert_not_called()
                mock_open.assert_called_once()

        def test_assign_media_list(self, audio_controller: AudioController, fake_data):
            """
            Test that `_read_media_list` builds the VLC media list and hands it to the list player.

            Expected result:
                - A VLC media is created for each media file, using its full path in the data directory
                - Each VLC media is added to the VLC media list
                - The VLC media list is set on the list player
            """
            media_list = mock.MagicMock()
            audio_controller._vlc_instance.media_list_new.return_value = media_list
            with mock.patch('builtins.open', mock.mock_open(read_data=json.dumps(fake_data))):
                audio_controller._read_media_list()
            media_list.add_media.assert_has_calls(
                [mock.call(audio_controller._vlc_instance.media_new.return_value)] * 5
            )
            audio_controller._vlc_instance.media_new.assert_has_calls([
                mock.call('/data/filename-1'),
                mock.call('/data/filename-2'),
                mock.call('/data/filename-3'),
                mock.call('/data/filename-4'),
                mock.call('/data/filename-5'),
            ])
            audio_controller._list_player.set_media_list.assert_called_once_with(media_list)

    class TestHeadphoneHandling:
        """
        Test the headphone output handling
        """

        @staticmethod
        def test_register_headphone_button(audio_controller: AudioController):
            """
            Test the `register_headphone_button` method.

            Expected result:
                - `handle_headphone_plug` is set as both the `when_pressed` and `when_released` callbacks
                - The button is stored as the headphone plug
                - The audio output is configured once
            """
            fake_button = mock.MagicMock()
            with mock.patch.object(AudioController, '_configure_audio_output'):
                audio_controller.register_headphone_button(fake_button)
                assert fake_button.when_pressed == audio_controller.handle_headphone_plug
                assert fake_button.when_released == audio_controller.handle_headphone_plug
                assert audio_controller._headphone_plug == fake_button
                # noinspection PyUnresolvedReferences
                audio_controller._configure_audio_output.assert_called_once()

        @staticmethod
        def test_configure_audio_output_headphone_plug_none(audio_controller: AudioController):
            """
            Test `_configure_audio_output` when no headphone button is registered.

            Expected result: The speaker ALSA state is restored
            """
            audio_controller._headphone_plug = None
            with mock.patch('bah.audio_controller.subprocess') as mock_subprocess:
                audio_controller._configure_audio_output()
                mock_subprocess.Popen.assert_called_once_with(
                    ['alsactl', 'restore', '--file', '/var/lib/alsa/asound_spk.state']
                )

        @staticmethod
        def test_configure_audio_output_headphone_plug_is_not_pressed(audio_controller: AudioController):
            """
            Test `_configure_audio_output` when the headphone button is not pressed (headphones plugged in).

            Expected result: The headphones ALSA state is restored
            """
            audio_controller._headphone_plug = mock.MagicMock()
            audio_controller._headphone_plug.is_pressed = False
            with mock.patch('bah.audio_controller.subprocess') as mock_subprocess:
                audio_controller._configure_audio_output()
                mock_subprocess.Popen.assert_called_once_with(
                    ['alsactl', 'restore', '--file', '/var/lib/alsa/asound_hp.state']
                )

        @staticmethod
        def test_configure_audio_output_headphone_plug_is_pressed(audio_controller: AudioController):
            """
            Test `_configure_audio_output` when the headphone button is pressed (headphones unplugged).

            Expected result: The speaker ALSA state is restored
            """
            audio_controller._headphone_plug = mock.MagicMock()
            audio_controller._headphone_plug.is_pressed = True
            with mock.patch('bah.audio_controller.subprocess') as mock_subprocess:
                audio_controller._configure_audio_output()
                mock_subprocess.Popen.assert_called_once_with(
                    ['alsactl', 'restore', '--file', '/var/lib/alsa/asound_spk.state']
                )

        @staticmethod
        def test_handle_headphone_plug(audio_controller: AudioController):
            """
            Test `handle_headphone_plug` when no headphone detection thread exists yet.

            Expected result:
                - A new detection thread targeting `_headphone_detection` is created, started and stored
                - An event is put in the headphone events queue
            """
            audio_controller._headphone_detect_thread = None
            audio_controller._headphone_events_queue = mock.MagicMock()
            with mock.patch('bah.audio_controller.threading') as mock_threading:
                audio_controller.handle_headphone_plug()
                # noinspection PyUnresolvedReferences
                audio_controller._headphone_events_queue.put.assert_called_once_with(None)
                mock_threading.Thread.assert_called_once_with(target=audio_controller._headphone_detection)
                mock_threading.Thread.return_value.start.assert_called_once()
                assert audio_controller._headphone_detect_thread is mock_threading.Thread.return_value

        @staticmethod
        def test_handle_headphone_plug_dead_thread(audio_controller: AudioController):
            """
            Test `handle_headphone_plug` when the previous headphone detection thread has finished.

            Expected result:
                - A new detection thread targeting `_headphone_detection` is created, started and stored
                - An event is put in the headphone events queue
            """
            audio_controller._headphone_detect_thread = mock.MagicMock()
            # noinspection PyUnresolvedReferences
            audio_controller._headphone_detect_thread.is_alive.return_value = False
            audio_controller._headphone_events_queue = mock.MagicMock()
            with mock.patch('bah.audio_controller.threading') as mock_threading:
                audio_controller.handle_headphone_plug()
                assert audio_controller._headphone_detect_thread is mock_threading.Thread.return_value
                mock_threading.Thread.assert_called_once_with(target=audio_controller._headphone_detection)
                mock_threading.Thread.return_value.start.assert_called_once()
                # noinspection PyUnresolvedReferences
                audio_controller._headphone_events_queue.put.assert_called_once_with(None)

        @staticmethod
        def test_handle_headphone_plug_alive_thread(audio_controller: AudioController):
            """
            Test `handle_headphone_plug` when a headphone detection thread is still running.

            Expected result:
                - No new detection thread is created or started
                - An event is put in the headphone events queue
            """
            audio_controller._headphone_detect_thread = mock.MagicMock()
            # noinspection PyUnresolvedReferences
            audio_controller._headphone_detect_thread.is_alive.return_value = True
            audio_controller._headphone_events_queue = mock.MagicMock()
            with mock.patch('bah.audio_controller.threading') as mock_threading:
                audio_controller.handle_headphone_plug()
                mock_threading.Thread.assert_not_called()
                mock_threading.Thread.return_value.start.assert_not_called()
                # noinspection PyUnresolvedReferences
                audio_controller._headphone_events_queue.put.assert_called_once_with(None)

        @staticmethod
        def test_headphone_detection(audio_controller: AudioController):
            """
            Test that `_headphone_detection` drains the events queue until it is empty, then configures the output.

            Expected result:
                - The queue is read with a 0.5 s timeout until it raises `queue.Empty`
                - The audio output is configured exactly once
            """
            audio_controller._configure_audio_output = mock.MagicMock()
            audio_controller._headphone_events_queue = mock.MagicMock()
            audio_controller._headphone_events_queue.get.side_effect = [None, None, None, queue.Empty]
            audio_controller._headphone_detection()
            # noinspection PyUnresolvedReferences
            audio_controller._headphone_events_queue.get.assert_has_calls([mock.call(timeout=0.5)] * 4)
            audio_controller._configure_audio_output.assert_called_once()

    class TestEventsHandling:
        """
        Test the events handling logic
        """

        @staticmethod
        def test_run(audio_controller):
            """
            Test that `run` dispatches each queued event to its handler, in order, until an EXIT event is received.

            Expected result:
                - PLAY_PAUSE_BUTTON calls `play_pause`
                - RIGHT_BUTTON and END_OF_MEDIA call `play_next`
                - LEFT_BUTTON calls `play_previous`
                - UP_BUTTON and DOWN_BUTTON call `_volume_up` and `_volume_down`
                - Unknown events are ignored
            """

            calls = []

            def play_pause_side_effect():
                calls.append('play-pause')

            def play_next_side_effect():
                calls.append('play-next')

            def play_previous_side_effect():
                calls.append('play-previous')

            def volume_down_side_effect():
                calls.append('volume-down')

            def volume_up_side_effect():
                calls.append('volume-up')

            with (mock.patch.object(AudioController, 'play_pause') as mock_play_pause,
                  mock.patch.object(AudioController, 'play_next') as mock_play_next,
                  mock.patch.object(AudioController, 'play_previous') as mock_play_previous,
                  mock.patch.object(AudioController, '_volume_down') as mock_volume_down,
                  mock.patch.object(AudioController, '_volume_up') as mock_volume_up):
                mock_play_pause.side_effect = play_pause_side_effect
                mock_play_next.side_effect = play_next_side_effect
                mock_play_previous.side_effect = play_previous_side_effect
                mock_volume_down.side_effect = volume_down_side_effect
                mock_volume_up.side_effect = volume_up_side_effect
                audio_controller.event_queue.put(EventType.PLAY_PAUSE_BUTTON)
                audio_controller.navigation_queue.put(EventType.LEFT_BUTTON)
                audio_controller.event_queue.put(EventType.UP_BUTTON)
                audio_controller.navigation_queue.put(EventType.RIGHT_BUTTON)
                audio_controller.event_queue.put(EventType.PLAY_PAUSE_BUTTON)
                audio_controller.event_queue.put(EventType.DOWN_BUTTON)
                audio_controller.navigation_queue.put(EventType.RIGHT_BUTTON)
                # noinspection PyTypeChecker
                audio_controller.event_queue.put(666)
                audio_controller.event_queue.put(EventType.EXIT)
                audio_controller.run()
                assert calls == [
                    'play-previous',
                    'play-next',
                    'play-next',
                    'play-pause',
                    'volume-up',
                    'play-pause',
                    'volume-down',
                ]

        @staticmethod
        def test_run_exits(audio_controller):
            """
            Test that `run` exits its loop when an EXIT event is put in the queue from another thread.

            Expected result: The thread running `run` terminates and can be joined
            """
            thread = threading.Thread(target=audio_controller.run)
            thread.start()
            time.sleep(1)
            audio_controller.event_queue.put(EventType.EXIT)
            thread.join()

        @staticmethod
        def test_handle_play_button(audio_controller):
            """
            Test the `handle_play_button` method.

            Expected result: A PLAY_PAUSE_BUTTON event is put in the event queue
            """
            audio_controller.handle_play_button()
            event = audio_controller.event_queue.get(timeout=0.1)
            assert event == EventType.PLAY_PAUSE_BUTTON

        @staticmethod
        def test_handle_next_button(audio_controller):
            """
            Test the `handle_next_button` method.

            Expected result: A RIGHT_BUTTON event is put in the event queue
            """
            audio_controller.handle_next_button()
            event = audio_controller.navigation_queue.get(timeout=0.1)
            assert event == EventType.RIGHT_BUTTON

        @staticmethod
        def test_handle_back_button(audio_controller):
            """
            Test the `handle_back_button` method.

            Expected result: A LEFT_BUTTON event is put in the event queue
            """
            audio_controller.handle_back_button()
            event = audio_controller.navigation_queue.get(timeout=0.1)
            assert event == EventType.LEFT_BUTTON

        @staticmethod
        def test_handle_up_button(audio_controller):
            """
            Test the `handle_up_button` method.

            Expected result: An UP_BUTTON event is put in the event queue
            """
            audio_controller.handle_up_button()
            event = audio_controller.event_queue.get(timeout=0.1)
            assert event == EventType.UP_BUTTON

        @staticmethod
        def test_handle_down_button(audio_controller):
            """
            Test the `handle_down_button` method.

            Expected result: A DOWN_BUTTON event is put in the event queue
            """
            audio_controller.handle_down_button()
            event = audio_controller.event_queue.get(timeout=0.1)
            assert event == EventType.DOWN_BUTTON

    class TestPlaylistNavigation:
        """
        Test the playlist navigation logic
        """

        @staticmethod
        def test_play_next_idle(
                audio_controller: AudioController
        ):
            """
            Test `play_next` when the controller is idle.

            Expected result:
                - The list player starts playing from the current media
                - The display shows 'Lecture' and the current media
                - The controller is playing
            """
            audio_controller._current_state = AudioControllerState.IDLE
            with mock.patch.object(
                    AudioController,
                    '_current_media_index',
                    new_callable=mock.PropertyMock,
                    return_value=1):
                audio_controller.play_next()
                audio_controller._list_player.play_item_at_index.assert_called_once_with(0)
                assert audio_controller._display_controller.top_text == 'Lecture'
                assert audio_controller._display_controller.main_text == '2: title-1'
                audio_controller._display_controller.update.assert_has_calls([mock.call()] * 2)
                assert audio_controller.is_playing
                assert audio_controller._target_media_index == audio_controller._current_media_index

        @staticmethod
        def test_play_next_playing(
                audio_controller
        ):
            """
            Test `play_next` when media is playing.

            Expected result:
                - The list player skips to the next media
                - The display shows the new current media
                - The controller is still playing
            """
            audio_controller._current_state = AudioControllerState.PLAYING
            with mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                   return_value=2):
                audio_controller._reset_target_media()
                audio_controller.play_next()
                audio_controller._list_player.play_item_at_index.assert_called_once_with(3)
                assert audio_controller._display_controller.main_text == '3: title-2'
                audio_controller._display_controller.update.assert_called_once()
                assert audio_controller.is_playing

        @staticmethod
        def test_play_previous_from_start(
                audio_controller: AudioController
        ):
            """
            Test `play_previous` when the current media is the first of the list.

            Expected result:
                - The list player wraps around and plays the last media of the list
                - The display shows 'Lecture'
                - The controller is playing
            """
            audio_controller._current_state = AudioControllerState.IDLE
            with mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                   return_value=0):
                audio_controller.play_previous()
                audio_controller._list_player.play_item_at_index.assert_called_once_with(9)
                assert audio_controller._current_state == AudioControllerState.PLAYING
                assert audio_controller._display_controller.top_text == 'Lecture'
                audio_controller._display_controller.update.assert_has_calls([mock.call()] * 2)

        @staticmethod
        def test_play_previous_playing(
                audio_controller
        ):
            """
            Test `play_previous` when media is playing and is not the first of the list.

            Expected result:
                - The list player goes back to the previous media
                - The display shows the new current media
                - The controller is still playing
            """
            audio_controller._current_state = AudioControllerState.PLAYING
            with mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                   return_value=1):
                audio_controller._reset_target_media()
                audio_controller.play_previous()
                audio_controller._list_player.play_item_at_index.assert_called_once_with(0)
                assert audio_controller._display_controller.main_text == '2: title-1'
                audio_controller._display_controller.update.assert_called_once()
                assert audio_controller.is_playing

        @staticmethod
        def test_play_next_paused(
                audio_controller
        ):
            """
            Test `play_next` when media is paused.

            Expected result:
                - Audio is muted, the list player skips to the next media and waits until it is playing
                - The media is paused again, rewound to the start, and audio is unmuted
                - The display shows the new current media
                - The controller is still paused
            """
            audio_controller._current_state = AudioControllerState.PAUSED
            audio_controller._list_player.get_state.side_effect = [
                vlc.State.Paused,
                vlc.State.Paused,
                vlc.State.Playing
            ]
            with mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                   return_value=2):
                audio_controller._reset_target_media()
                audio_controller.play_next()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.get_instance().media_list_player_new().play_item_at_index(3),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().pause(),
                    mock.call.set_time(0),
                    mock.call.audio_set_mute(False)
                ])
                assert audio_controller._display_controller.main_text == '3: title-2'
                audio_controller._display_controller.update.assert_called_once()
                assert audio_controller.is_paused

        @staticmethod
        def test_play_previous_paused(
                audio_controller
        ):
            """
            Test `play_previous` when media is paused and is not the first of the list.

            Expected result:
                - Audio is muted, the list player goes back to the previous media and waits until it is playing
                - The media is paused again, rewound to the start, and audio is unmuted
                - The display shows the new current media
                - The controller is still paused
            """
            audio_controller._current_state = AudioControllerState.PAUSED
            audio_controller._list_player.get_state.side_effect = [vlc.State.Paused, vlc.State.Paused,
                                                                   vlc.State.Playing]
            with mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                   return_value=2):
                audio_controller._reset_target_media()
                audio_controller.play_previous()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.get_instance().media_list_player_new().play_item_at_index(1),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().pause(),
                    mock.call.set_time(0),
                    mock.call.audio_set_mute(False)
                ])
                assert audio_controller._display_controller.main_text == '3: title-2'
                audio_controller._display_controller.update.assert_called_once()
                assert audio_controller.is_paused

        def test_multiple_next_while_idle(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_next` calls (RIGHT_BUTTON events) when the controller is idle.

            Expected result:
                - The first press does not skip the current media, each following press moves the target media forward
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and audio is unmuted
                - The display shows 'Lecture' and the controller is playing
            """
            audio_controller._current_state = AudioControllerState.IDLE
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.RIGHT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(
                      AudioController,
                      '_current_media_index',
                      new_callable=mock.PropertyMock,
                      return_value=3),
                  ):
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(3),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_playing
                assert audio_controller._display_controller.top_text == 'Lecture'
                mock_set_main_text.assert_has_calls([
                    mock.call('1: title-0'),
                    mock.call('2: title-1'),
                    mock.call('3: title-2'),
                    mock.call('4: title-3'),
                ])

        def test_multiple_next_while_playing(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_next` calls (RIGHT_BUTTON events) when media is playing.

            Expected result:
                - Each press moves the target media forward, wrapping around to the start of the list
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and audio is unmuted
                - The controller is still playing
            """
            audio_controller._current_state = AudioControllerState.PLAYING
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.RIGHT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(
                      AudioController,
                      '_current_media_index',
                      new_callable=mock.PropertyMock,
                      return_value=8),
                  ):
                audio_controller._reset_target_media()
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(2),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_playing
                mock_set_main_text.assert_has_calls([
                    mock.call('10: title-9'),
                    mock.call('1: title-0'),
                    mock.call('2: title-1'),
                    mock.call('9: title-8'),
                ])

        def test_multiple_next_while_paused(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_next` calls (RIGHT_BUTTON events) when media is paused.

            Expected result:
                - Each press moves the target media forward
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and waits until it is playing
                - The media is paused again, rewound to the start, and audio is unmuted
                - The controller is still paused
            """
            audio_controller._current_state = AudioControllerState.PAUSED
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.RIGHT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            audio_controller._list_player.get_state.side_effect = [
                vlc.State.Opening,
                vlc.State.Opening,
                vlc.State.Playing
            ]
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(
                      AudioController,
                      '_current_media_index',
                      new_callable=mock.PropertyMock,
                      return_value=2),
                  ):
                audio_controller._reset_target_media()
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(6),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().pause(),
                    mock.call.set_time(0),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_paused
                mock_set_main_text.assert_has_calls([
                    mock.call('4: title-3'),
                    mock.call('5: title-4'),
                    mock.call('6: title-5'),
                    mock.call('3: title-2'),
                ])

        def test_multiple_previous_while_idle(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_previous` calls (LEFT_BUTTON events) when the controller is idle.

            Expected result:
                - Each press moves the target media backward, wrapping around to the end of the list
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and audio is unmuted
                - The display shows 'Lecture' and the controller is playing
            """
            audio_controller._current_state = AudioControllerState.IDLE
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.LEFT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(
                      AudioController,
                      '_current_media_index',
                      new_callable=mock.PropertyMock,
                      return_value=0),
                  ):
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(6),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_playing
                assert audio_controller._display_controller.top_text == 'Lecture'
                mock_set_main_text.assert_has_calls([
                    mock.call('10: title-9'),
                    mock.call('9: title-8'),
                    mock.call('8: title-7'),
                    mock.call('1: title-0'),
                ])

        def test_multiple_previous_while_playing(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_previous` calls (LEFT_BUTTON events) when media is playing.

            Expected result:
                - Each press moves the target media backward, wrapping around to the end of the list
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and audio is unmuted
                - The controller is still playing
            """
            audio_controller._current_state = AudioControllerState.PLAYING
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.LEFT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(
                      AudioController,
                      '_current_media_index',
                      new_callable=mock.PropertyMock,
                      return_value=2),
                  ):
                audio_controller._reset_target_media()
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(8),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_playing
                mock_set_main_text.assert_has_calls([
                    mock.call('2: title-1'),
                    mock.call('1: title-0'),
                    mock.call('10: title-9'),
                    mock.call('3: title-2'),
                ])

        def test_multiple_previous_while_paused(self, audio_controller: AudioController):
            """
            Test multiple rapid `play_previous` calls (LEFT_BUTTON events) when media is paused.

            Expected result:
                - Each press moves the target media backward, wrapping around to the end of the list
                - While presses are pending, audio is muted and only the target media is displayed
                - Once the queue is empty, the list player plays the final target media and waits until it is playing
                - The media is paused again, rewound to the start, and audio is unmuted
                - The controller is still paused
            """
            audio_controller._current_state = AudioControllerState.PAUSED
            button_presses = 4
            for _ in range(button_presses):
                audio_controller.navigation_queue.put(EventType.LEFT_BUTTON)
            audio_controller.event_queue.put(EventType.EXIT)
            audio_controller._list_player.get_state.side_effect = [vlc.State.Opening, vlc.State.Opening,
                                                                   vlc.State.Playing]
            with (mock.patch.object(FakeDisplayController, 'set_main_text') as mock_set_main_text,
                  mock.patch.object(AudioController, '_current_media_index', new_callable=mock.PropertyMock,
                                    return_value=2),
                  ):
                audio_controller._reset_target_media()
                audio_controller.run()
                audio_controller._vlc_player.assert_has_calls([
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().play_item_at_index(8),
                    mock.call.audio_set_mute(True),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().get_state(),
                    mock.call.get_instance().media_list_player_new().pause(),
                    mock.call.set_time(0),
                    mock.call.audio_set_mute(False),
                ])
                assert audio_controller.is_paused
                mock_set_main_text.assert_has_calls([
                    mock.call('2: title-1'),
                    mock.call('1: title-0'),
                    mock.call('10: title-9'),
                    mock.call('3: title-2'),
                ])

    class TestVolumeControl:
        """
        Test volume control logic
        """

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_down(mock_current_volume, audio_controller):
            """
            Test `_volume_down` when the volume is above the minimum.

            Expected result:
                - The volume is decremented by one step
                - The volume is displayed
            """
            mock_current_volume.return_value = 4
            audio_controller._volume_down()
            audio_controller._vlc_player.audio_set_volume.assert_called_once_with(30)
            assert audio_controller._display_controller.top_text == 'Volume: 4'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_down_min(mock_current_volume, audio_controller):
            """
            Test `_volume_down` when one step down reaches the minimum.

            Expected result:
                - The volume is set to zero
                - The volume is displayed
            """
            mock_current_volume.return_value = 1
            audio_controller._volume_down()
            audio_controller._vlc_player.audio_set_volume.assert_called_once_with(0)
            assert audio_controller._display_controller.top_text == 'Volume: 1'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_down_min2(mock_current_volume, audio_controller):
            """
            Test `_volume_down` when the volume is already at the minimum.

            Expected result:
                - The volume is not changed
                - The volume is displayed
            """
            mock_current_volume.return_value = 0
            audio_controller._volume_down()
            audio_controller._vlc_player.audio_set_volume.assert_not_called()
            assert audio_controller._display_controller.top_text == 'Volume: 0'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_up(mock_current_volume, audio_controller):
            """
            Test `_volume_up` when the volume is below the maximum.

            Expected result:
                - The volume is incremented by one step
                - The volume is displayed
            """
            mock_current_volume.return_value = 6
            audio_controller._volume_up()
            audio_controller._vlc_player.audio_set_volume.assert_called_once_with(70)
            assert audio_controller._display_controller.top_text == 'Volume: 6'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_up_max(mock_current_volume, audio_controller):
            """
            Test `_volume_up` when one step up reaches the maximum.

            Expected result:
                - The volume is set to the maximum
                - The volume is displayed
            """
            mock_current_volume.return_value = 9
            audio_controller._volume_up()
            audio_controller._vlc_player.audio_set_volume.assert_called_once_with(100)
            assert audio_controller._display_controller.top_text == 'Volume: 9'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        @mock.patch.object(AudioController, 'current_volume', new_callable=mock.PropertyMock)
        def test_volume_up_max2(mock_current_volume, audio_controller):
            """
            Test `_volume_up` when the volume is already at the maximum.

            Expected result:
                - The volume is not changed
                - The volume is displayed
            """
            mock_current_volume.return_value = 10
            audio_controller._volume_up()
            audio_controller._vlc_player.audio_set_volume.assert_not_called()
            assert audio_controller._display_controller.top_text == 'Volume: 10'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        def test_display_volume(audio_controller):
            """
            Test the `_display_volume` method.

            Expected result:
                - The display top text shows the VLC volume converted to the 0-10 scale
                - The display is updated
            """
            audio_controller._vlc_player.audio_get_volume.return_value = 80
            audio_controller._display_volume()
            assert audio_controller._display_controller.top_text == 'Volume: 8'

    class TestPlayPause:
        """
        Test the play/pause logic
        """

        @staticmethod
        def test_play_pause_while_idle(audio_controller):
            """
            Test `play_pause` when the controller is idle.

            Expected result:
                - The list player starts playing
                - The display shows 'Lecture' and the current media
                - The controller is playing
            """
            audio_controller._current_state = AudioControllerState.IDLE
            audio_controller._vlc_media_list.index_of_item.return_value = 0
            audio_controller.play_pause()
            audio_controller._list_player.play.assert_called_once()
            assert audio_controller.is_playing
            assert audio_controller._display_controller.top_text == 'Lecture'
            assert audio_controller._display_controller.main_text == '1: title-0'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        def test_play_pause_while_paused(audio_controller):
            """
            Test `play_pause` when the controller is paused.

            Expected result:
                - The media is rewound by 2 seconds before resuming
                - The list player resumes playing
                - The display shows 'Lecture' and the current media
                - The controller is playing
            """
            audio_controller._vlc_media_list.index_of_item.return_value = 0
            audio_controller._current_state = AudioControllerState.PAUSED
            audio_controller._vlc_player.get_time.return_value = 10000
            audio_controller.play_pause()
            audio_controller._vlc_player.set_time.assert_called_once_with(8000)
            audio_controller._list_player.play.assert_called_once()
            assert audio_controller.is_playing
            assert audio_controller._display_controller.top_text == 'Lecture'
            assert audio_controller._display_controller.main_text == '1: title-0'
            audio_controller._display_controller.update.assert_called_once()

        @staticmethod
        def test_play_pause_while_playing(audio_controller):
            """
            Test `play_pause` when the controller is playing.

            Expected result:
                - The list player is paused
                - The display shows 'Pause'
                - The controller is paused
            """
            audio_controller._current_state = AudioControllerState.PLAYING
            audio_controller.play_pause()
            audio_controller._list_player.pause.assert_called_once()
            assert audio_controller.is_paused
            assert audio_controller._display_controller.top_text == 'Pause'
            audio_controller._display_controller.update.assert_called_once()
