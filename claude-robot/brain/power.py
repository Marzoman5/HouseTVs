"""Batteries: the laptop's, which everything here runs on, and the robot's own. Says when one needs the charger."""
import ctypes
import time

LOW = (20, 8)  # percent at which it speaks up. Windows shuts this laptop down at 2.
AGAIN = 30     # above this, the next time it runs low is worth a new warning


class _Power(ctypes.Structure):
    _fields_ = [("plugged", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]


def laptop():
    """(percent, plugged in). None instead of percent without a battery, or if Windows doesn't know."""
    p = _Power()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)) or p.percent > 100:
        return None, False
    return p.percent, p.plugged == 1


class Battery:
    def __init__(self):
        self.before, self.told = None, 101

    def low(self, percent, charging):
        """True when it is time to speak. Two readings in a row must agree: a motor that starts pulls the voltage down."""
        before, self.before = self.before, percent
        if percent is None or before is None:
            return False
        percent = max(percent, before)
        if percent > AGAIN:
            self.told = 101
        level = min((at for at in LOW if percent <= at), default=101)
        if charging or level >= self.told:
            return False
        self.told = level
        return True


def watch(robot, tell, every=60):
    """Runs for as long as the brain does. tell(text) speaks."""
    mine, pc = Battery(), Battery()
    while True:
        percent, plugged = laptop()
        if pc.low(percent, plugged):
            tell(f"The laptop is at {percent} percent. Please plug it in. Without it I stop working.")
        try:
            state = robot.call("sys.status")
            if mine.low(state.get("battery"), state.get("charging")):
                tell(f"My battery is at {state['battery']} percent. Please plug me in.")
        except Exception as e:  # out of reach for a moment: the next round asks again
            print(f"can't read the robot's battery: {type(e).__name__}", flush=True)
        time.sleep(every)
