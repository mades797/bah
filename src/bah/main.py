"""
BAH main module
"""
import time

from display_controller import SSD1306
from gpiozero import Button

from bah.battery_manager import BatteryManager
from bah.audio_controller import AudioController
from bah.exceptions import BAHException
from bah.bah_logging import setup_logger
from bah.network_sync import NetworkSync

# Debounce delay (in seconds) applied to the mechanical push buttons to filter contact bounce
BUTTON_BOUNCE_TIME = 0.05


def main() -> None:
    """
    Main entry point

    :return:
    """

    logger = setup_logger('bah-main')
    try:
        logger.info('Starting BAH')
        button_1 = Button(13, bounce_time=BUTTON_BOUNCE_TIME)
        button_4 = Button(27, bounce_time=BUTTON_BOUNCE_TIME)
        button_5 = Button(22, bounce_time=BUTTON_BOUNCE_TIME)
        button_3 = Button(26, bounce_time=BUTTON_BOUNCE_TIME)
        button_2 = Button(6, bounce_time=BUTTON_BOUNCE_TIME)
        headphone = Button(25, pull_up=True, bounce_time=BUTTON_BOUNCE_TIME)
        display_controller = SSD1306()
        display_controller.set_top_text('Initialization...')
        display_controller.begin()
        try:
            # If a failure occurs beyond this point, we can display an error on the display
            audio_controller = AudioController(display_controller)
            button_1.when_released = audio_controller.handle_play_button
            button_2.when_released = audio_controller.handle_next_button
            button_3.when_released = audio_controller.handle_back_button
            button_4.when_released = audio_controller.handle_up_button
            button_5.when_released = audio_controller.handle_down_button
            audio_controller.register_headphone_button(headphone)
            network_sync = NetworkSync(display_controller, audio_controller)
            network_sync.run_async()
            battery_manager = BatteryManager(display_controller)
            battery_manager.run_async()
            while not network_sync.initialized or not battery_manager.initialized:
                time.sleep(0.5)
            display_controller.set_top_text('Prêt')
            display_controller.update()

            audio_controller.run()
        except BAHException:
            display_controller.set_top_text('Erreur!')
            display_controller.update()
            raise
    except BAHException as error:
        logger.error('Failed to initialize BAH: %s', error)


if __name__ == '__main__':
    main()
