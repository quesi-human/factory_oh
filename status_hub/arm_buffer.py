from collections import deque
from math import isfinite


class ArmBuffer:
    def __init__(self, chunk_size=8):
        self.size = chunk_size
        self.queue = deque()
        self.phase = "IDLE"
        self.job = None
        self.pose = None
        self.generation = 0

    def start(self, job):
        if not job or self.phase != "IDLE":
            raise ValueError("not_ready")
        self.job, self.phase = job, "PICK"
        self.generation += 1
        return self.generation

    @staticmethod
    def vector(values):
        pose = tuple(float(v) for v in values)
        if len(pose)!=6 or not all(map(isfinite,pose)):
            raise ValueError("invalid_pose")
        return pose

    def enqueue(self, generation, actions):
        if generation != self.generation or self.phase!="PICK" or self.queue:
            raise ValueError("unexpected_chunk")
        batch = [self.vector(a) for a in actions]
        if not 0 < len(batch) <= self.size:
            raise ValueError("invalid_chunk")
        self.queue.extend(batch)

    def tick(self):
        if self.phase=="HOLD":
            return self.pose
        if self.phase=="PICK" and self.queue:
            return self.queue.popleft()
        return None

    def hold(self, job, measured, grasped, lifted):
        if self.phase!="PICK" or job!=self.job:
            raise ValueError("unexpected_hold")
        self.queue.clear()
        self.generation += 1
        self.phase = "FAULT"
        if grasped is not True or lifted is not True:
            return False
        self.pose = self.vector(measured)
        self.phase = "HOLD"
        return True

    def place(self, job, stationary):
        if self.phase!="HOLD" or job!=self.job or stationary is not True:
            raise ValueError("unexpected_place")
        self.phase="PLACE"

    def released(self):
        if self.phase!="PLACE":
            raise ValueError("unexpected_release")
        self.pose=self.job=None
        self.phase="IDLE"
