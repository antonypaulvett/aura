import os
import subprocess
import pyttsx3 
import platform as _platform
import speech_recognition as sr
import threading
import queue
from typing import Optional

USER_HOME = os.path.expanduser("~")

FOLDER_MAP = {
    "downloads": {"Windows": os.path.join(USER_HOME, "Downloads"), "Darwin": os.path.join(USER_HOME, "Downloads"), "Linux": os.path.join(USER_HOME, "Downloads")},
    "documents": {"Windows": os.path.join(USER_HOME, "Documents"), "Darwin": os.path.join(USER_HOME, "Documents"), "Linux": os.path.join(USER_HOME, "Documents")},
    "desktop": {"Windows": os.path.join(USER_HOME, "Desktop"), "Darwin": os.path.join(USER_HOME, "Desktop"), "Linux": os.path.join(USER_HOME, "Desktop")},
    "pictures": {"Windows": os.path.join(USER_HOME, "Pictures"), "Darwin": os.path.join(USER_HOME, "Pictures"), "Linux": os.path.join(USER_HOME, "Pictures")},
}

APP_MAP = {
    "calculator": {"Windows": "calc", "Darwin": "open -a Calculator", "Linux": "gnome-calculator"},
    "notepad": {"Windows": "notepad", "Darwin": "open -a TextEdit", "Linux": "gedit"},
}


class TTSEngine:
    """Thread-safe TTS engine that creates fresh instance per speech"""
    
    def __init__(self):
        self.speech_queue = queue.Queue()
        self.worker_thread = threading.Thread(target=self._process_queue, daemon=True)
        self.worker_thread.start()
    
    def _process_queue(self):
        """Worker thread that processes speech requests"""
        while True:
            text = self.speech_queue.get()
            if text is None:  # Shutdown signal
                break
            try:
                # Create fresh engine instance for each speech
                engine = pyttsx3.init()
                engine.say(text)
                engine.runAndWait()
                # Engine will be garbage collected after use
                del engine
            except Exception as e:
                print(f"TTS Error: {e}")
            finally:
                self.speech_queue.task_done()
    
    def speak(self, text: str):
        """Queue text for speech (non-blocking)"""
        if text:
            self.speech_queue.put(text)
    
    def wait_until_done(self):
        """Wait for all queued speech to complete"""
        self.speech_queue.join()
    
    def shutdown(self):
        """Gracefully shutdown the TTS engine"""
        self.speech_queue.put(None)
        self.worker_thread.join()


# Global TTS instance
_tts = TTSEngine()


def speak(text: str):
    """Non-blocking speech function"""
    _tts.speak(text)


def listen() -> Optional[str]:
    """Capture voice input and convert to text"""
    recognizer = sr.Recognizer()
    
    try:
        with sr.Microphone() as source:
            print("Listening...")
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
        
        print("Processing speech...")
        text = recognizer.recognize_google(audio, language='en-US')
        print(f"You said: {text}")
        return text.lower()
    except sr.WaitTimeoutError:
        print("No speech detected")
        return None
    except sr.UnknownValueError:
        print("Could not understand audio")
        return None
    except sr.RequestError as e:
        print(f"Could not request results; {e}")
        return None
    except Exception as e:
        print(f"Error: {e}")
        return None


def run_command_if_present(command: dict) -> dict:
    """Execute system commands (open apps/folders)"""
    if not command or not isinstance(command, dict):
        return {"status": "no_command"}
    
    action = command.get("action")
    target = command.get("target")
    os_name = _platform.system()
    
    if action == "open_app":
        app_entry = APP_MAP.get(target)
        if not app_entry:
            return {"status": "failed", "reason": f"unknown app {target}"}
        cmd = app_entry.get(os_name)
        if not cmd:
            return {"status": "failed", "reason": f"no mapping for {target} on {os_name}"}
        try:
            if os_name == "Windows":
                subprocess.Popen([cmd])
            else:
                subprocess.Popen(cmd.split())
            return {"status": "ok", "ran": cmd}
        except Exception as e:
            return {"status": "failed", "reason": str(e)}
    
    if action == "open_folder":
        folder_entry = FOLDER_MAP.get(target)
        if not folder_entry:
            return {"status": "failed", "reason": f"unknown folder {target}"}
        path = folder_entry.get(os_name)
        if not path:
            return {"status": "failed", "reason": f"no path for {target} on {os_name}"}
        if not os.path.exists(path):
            return {"status": "failed", "reason": f"path does not exist: {path}"}
        try:
            if os_name == "Windows":
                os.startfile(path)
            elif os_name == "Darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return {"status": "ok", "ran": path}
        except Exception as e:
            return {"status": "failed", "reason": str(e)}
    
    return {"status": "failed", "reason": "unsupported action"}


def parse_command(text: str) -> Optional[dict]:
    """Parse voice text into a command dictionary"""
    if not text:
        return None
    
    text = text.lower()
    
    # App commands
    if "calculator" in text:
        return {"action": "open_app", "target": "calculator"}
    elif "notepad" in text or "text edit" in text:
        return {"action": "open_app", "target": "notepad"}
    
    # Folder commands
    elif "downloads" in text:
        return {"action": "open_folder", "target": "downloads"}
    elif "documents" in text:
        return {"action": "open_folder", "target": "documents"}
    elif "desktop" in text:
        return {"action": "open_folder", "target": "desktop"}
    elif "pictures" in text:
        return {"action": "open_folder", "target": "pictures"}
    
    return None


def process_voice_command():
    """Process a single voice command"""
    # Wait for any ongoing speech to finish before listening
    _tts.wait_until_done()
    
    text = listen()
    
    if not text:
        speak("I didn't catch that")
        return
    
    # Parse the command
    command = parse_command(text)
    
    if command:
        result = run_command_if_present(command)
        if result["status"] == "ok":
            speak(f"Opening {command['target']}")
        else:
            speak(f"Sorry, I couldn't open {command['target']}")
    else:
        speak("I don't understand that command")


def main():
    """Main loop for voice assistant"""
    speak("Voice assistant ready. Say a command.")
    
    try:
        while True:
            process_voice_command()
    except KeyboardInterrupt:
        speak("Goodbye")
        _tts.shutdown()
        print("\nShutting down...")


if __name__ == "__main__":
    main()