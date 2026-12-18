from app.input_handler import listen
from app.state import BIMOState
from app.turn import CaptureError


def session_loop(wake, controller, *, capture=listen):
    """One manual request or one hands-free session. The mic closes during output."""
    in_session = False
    try:
        while True:
            controller.state = (BIMOState.ACTIVE_LISTENING if in_session
                                else BIMOState.PASSIVE_LISTENING)
            recording = capture(wake, in_session=in_session)
            if recording is None:
                print("[BIMO] Bye BIMO detected.")
                controller.state = BIMOState.SPEAKING
                try:
                    controller.tts.speak("See you later!")
                except Exception as error:
                    print(f"[ERROR][TTS] {type(error).__name__}")
                return

            controller.run_once(recording)
            if recording.manual:
                return
            del recording  # Do not hold a user's audio while waiting for the next turn.
            in_session = True
            wake.reset()
    except CaptureError as error:
        print(f"[BIMO] {error}")
    finally:
        controller.llm.reset_history()
        controller.state = BIMOState.IDLE
        wake.reset()
