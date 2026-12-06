"""BCM GPIO motor outputs matching the Revision B schematic."""

from __future__ import annotations


class DispensingMotor:
    """One direction DRV8871; the driver's IN2 is hard-wired to ground."""
    def __init__(self, nozzle: int, pins: dict):
        import RPi.GPIO as GPIO
        self.GPIO = GPIO
        self.pin = int(pins[f"nozzle_{nozzle}"])
        self.pwm = None
        try:
            GPIO.setup(self.pin, GPIO.OUT, initial=GPIO.LOW)
            self.pwm = GPIO.PWM(self.pin, 1000)
            self.pwm.start(0)
        except Exception:
            if self.pwm is not None:
                try:
                    self.pwm.stop()
                except Exception:
                    pass
            GPIO.cleanup([self.pin])
            raise

    def start(self, duty: float) -> None:
        self.pwm.ChangeDutyCycle(float(duty))

    def stop(self) -> None:
        self.pwm.ChangeDutyCycle(0)
        self.GPIO.output(self.pin, self.GPIO.LOW)

    def close(self) -> None:
        try:
            self.stop()
        finally:
            try:
                self.pwm.stop()
            finally:
                self.GPIO.cleanup([self.pin])


class SwingMotor:
    def __init__(self, pins: dict):
        import RPi.GPIO as GPIO
        self.GPIO = GPIO
        self.a_pin, self.b_pin = int(pins["swing_in1"]), int(pins["swing_in2"])
        self.a = self.b = None
        try:
            GPIO.setup(self.a_pin, GPIO.OUT, initial=GPIO.LOW)
            GPIO.setup(self.b_pin, GPIO.OUT, initial=GPIO.LOW)
            self.a, self.b = GPIO.PWM(self.a_pin, 1000), GPIO.PWM(self.b_pin, 1000)
            self.a.start(0)
            self.b.start(0)
        except Exception:
            for pwm in (self.a, self.b):
                if pwm is not None:
                    try:
                        pwm.stop()
                    except Exception:
                        pass
            GPIO.cleanup([self.a_pin, self.b_pin])
            raise

    def drive(self, direction: str, duty: float) -> None:
        if direction not in ("forward", "reverse"):
            raise ValueError("direction must be forward or reverse")
        self.stop()
        (self.a if direction == "forward" else self.b).ChangeDutyCycle(float(duty))

    def stop(self) -> None:
        self.a.ChangeDutyCycle(0)
        self.b.ChangeDutyCycle(0)
        self.GPIO.output(self.a_pin, self.GPIO.LOW)
        self.GPIO.output(self.b_pin, self.GPIO.LOW)

    def close(self) -> None:
        try:
            self.stop()
        finally:
            try:
                self.a.stop()
            finally:
                try:
                    self.b.stop()
                finally:
                    self.GPIO.cleanup([self.a_pin, self.b_pin])


class BlowerRelay:
    def __init__(self, pin: int, active_level: str):
        import RPi.GPIO as GPIO
        if active_level not in ("HIGH", "LOW"):
            raise ValueError("configure the measured relay active level as HIGH or LOW")
        self.GPIO, self.pin = GPIO, int(pin)
        self.active = GPIO.HIGH if active_level == "HIGH" else GPIO.LOW
        self.inactive = GPIO.LOW if self.active == GPIO.HIGH else GPIO.HIGH
        try:
            GPIO.setup(self.pin, GPIO.OUT, initial=self.inactive)
        except Exception:
            GPIO.cleanup([self.pin])
            raise

    def start(self) -> None:
        self.GPIO.output(self.pin, self.active)

    def stop(self) -> None:
        self.GPIO.output(self.pin, self.inactive)

    def close(self) -> None:
        try:
            self.stop()
        finally:
            self.GPIO.cleanup([self.pin])
