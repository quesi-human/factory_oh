from queue import SimpleQueue
from threading import Thread


class Driver:
    def __init__(self,root):
        self.answers=SimpleQueue()

    def ready(self):
        return True

    def begin(self,step):
        if step["phase"]!="FEED":
            raise ValueError("feed_only")
        self.token=step["step_id"][-6:]
        print("MANUAL FEED: confirm one block placed on stopped belt",flush=True)
        def confirm():
            try:
                self.answers.put(input("Type "+self.token+" to confirm: ").strip())
            except EOFError:
                self.answers.put("")
        Thread(target=confirm,daemon=True).start()

    def poll(self):
        if not self.answers.empty():
            return {"fed":self.answers.get()==self.token}

    def stop(self):
        print("STOP: do not feed",flush=True)
