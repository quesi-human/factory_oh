import json
import math
import time


def poses(path):
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("measured") is not True:
        raise ValueError("measured map poses required")
    for name in ("HOME","A","B"):
        values=data.get(name)
        if (not isinstance(values,list) or len(values)!=3 or
                not all(type(v) in (int,float) and math.isfinite(v) for v in values)):
            raise ValueError(name)
    if len({tuple(data[k][:2]) for k in ("HOME","A","B")})!=3:
        raise ValueError("duplicate stations")
    return data


class Driver:
    def __init__(self,root):
        self.cfg=poses(root/"stations.json")
        import rclpy
        from nav2_msgs.action import NavigateToPose
        from rclpy.action import ActionClient
        from action_msgs.msg import GoalStatus
        from nav_msgs.msg import Odometry
        from rclpy.qos import QoSProfile, ReliabilityPolicy
        rclpy.init()
        self.ros=rclpy
        self.success=GoalStatus.STATUS_SUCCEEDED
        self.nav=rclpy.create_node("factory_oh_navigation")
        self.action=ActionClient(self.nav,NavigateToPose,"navigate_to_pose")
        self.goal_type=NavigateToPose.Goal
        self.last=0
        self.still=None
        self.moving=False
        self.arrived=False
        qos=QoSProfile(depth=1,reliability=ReliabilityPolicy.BEST_EFFORT)
        self.sub=self.nav.create_subscription(Odometry,"odom",self.odometry,qos)

    def odometry(self,msg):
        now=time.monotonic()
        stamp=msg.header.stamp
        timestamp=stamp.sec*10**9+stamp.nanosec
        age=self.nav.get_clock().now().nanoseconds-timestamp
        if not -50000000<=age<400000000 or timestamp<=getattr(self,"stamp",0):
            self.still=None
            return
        self.stamp=timestamp
        v=msg.twist.twist
        if now-self.last>.4:
            self.still=None
        self.last=now
        if math.hypot(v.linear.x,v.linear.y)<.01 and abs(v.angular.z)<.02:
            if self.still is None:
                self.still=now
        else:
            self.still=None

    def stationary(self):
        now=time.monotonic()
        return self.still is not None and now-self.last<.4 and now-self.still>.5

    def ready(self):
        self.ros.spin_once(self.nav,timeout_sec=.02)
        return self.stationary() and self.action.server_is_ready()

    def check_stationary(self):
        if not self.ready():
            raise RuntimeError("Check odometry, standstill and Nav2")

    def begin(self,step):
        from geometry_msgs.msg import PoseStamped
        if step["phase"] not in ("DOCK","DELIVER","RETURN"):
            raise ValueError("navigation phase")
        self.station=step["context"]["destination"] if step["phase"]=="DELIVER" else "HOME"
        x,y,yaw=self.cfg[self.station]
        goal=PoseStamped()
        goal.header.frame_id="map"
        goal.header.stamp=self.nav.get_clock().now().to_msg()
        goal.pose.position.x=float(x)
        goal.pose.position.y=float(y)
        goal.pose.orientation.z=math.sin(yaw/2)
        goal.pose.orientation.w=math.cos(yaw/2)
        self.arrived=False
        if not self.action.server_is_ready():
            raise RuntimeError("Nav2 unavailable")
        request=self.goal_type()
        request.pose=goal
        self.handle=None
        self.pending=self.action.send_goal_async(request)
        self.moving=True

    def poll(self):
        self.ros.spin_once(self.nav,timeout_sec=.01)
        if not self.arrived:
            if not self.pending.done():
                return None
            if self.handle is None:
                self.handle=self.pending.result()
                if not self.handle.accepted:
                    self.moving=False
                    raise RuntimeError("goal rejected")
                self.pending=self.handle.get_result_async()
                return None
            if self.pending.result().status!=self.success:
                raise RuntimeError("navigation failed")
            self.moving=False
            self.arrived=True
            self.still=None
        if self.stationary():
            return dict(arrived=True,stationary=True,station=self.station)

    def stop(self):
        if self.moving:
            if self.handle is None:
                self.ros.spin_until_future_complete(self.nav,self.pending,timeout_sec=1.)
                if not self.pending.done():
                    raise RuntimeError("Goal status unknown. Check physical stop.")
                self.handle=self.pending.result()
            if self.handle.accepted:
                cancel=self.handle.cancel_goal_async()
                self.ros.spin_until_future_complete(self.nav,cancel,timeout_sec=1.)
                if not cancel.done() or not cancel.result().goals_canceling:
                    raise RuntimeError("Cancellation unconfirmed. Check physical stop.")
