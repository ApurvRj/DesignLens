from abc import ABC, abstractmethod


class Vehicle:
    def __init__(self, license_plate: str, vehicle_type: str):
        self.license_plate = license_plate
        self.vehicle_type = vehicle_type


class ParkingLotManager:
    """God class with planted SRP, OCP, and DIP violations."""

    def __init__(self):
        self.spots = []
        self.tickets = {}
        self.revenue = 0.0

    def park_vehicle(self, vehicle: Vehicle):
        # OCP violation: hard-coded vehicle_type branching
        if vehicle.vehicle_type == "CAR":
            fee = 20.0
        elif vehicle.vehicle_type == "TRUCK":
            fee = 50.0
        else:
            fee = 10.0
        self.revenue += fee
        return fee

    def save_ticket_to_postgres(self, ticket_id: str):
        # SRP + DIP violation: persistence mixed directly into domain manager
        pass

    def send_sms_receipt(self, phone: str, message: str):
        # SRP violation: notification logic inside ParkingLotManager
        pass

    def generate_daily_pdf_report(self):
        # SRP violation: reporting mixed with core parking logic
        pass


class WorkerInterface(ABC):
    @abstractmethod
    def park(self):
        pass

    @abstractmethod
    def charge_ev(self):
        pass

    @abstractmethod
    def wash_car(self):
        pass

    @abstractmethod
    def valet_deliver(self):
        pass

    @abstractmethod
    def inspect_truck(self):
        pass
