from abc import ABC, abstractmethod


class SchedulingStrategy(ABC):
    @abstractmethod
    def select_elevator(self, elevators: list, floor: int) -> object:
        pass


class NearestElevatorStrategy(SchedulingStrategy):
    def select_elevator(self, elevators: list, floor: int) -> object:
        return elevators[0]


class ElevatorObserver(ABC):
    @abstractmethod
    def on_floor_changed(self, elevator_id: int, floor: int) -> None:
        pass


class DisplayBoard(ElevatorObserver):
    def on_floor_changed(self, elevator_id: int, floor: int) -> None:
        pass


class Elevator:
    def __init__(self, elevator_id: int):
        self.elevator_id = elevator_id
        self.current_floor = 0
        self.observers: list[ElevatorObserver] = []

    def attach(self, observer: ElevatorObserver) -> None:
        self.observers.append(observer)

    def move_to(self, floor: int) -> None:
        self.current_floor = floor


class ElevatorController:
    def __init__(self, strategy: SchedulingStrategy):
        self.strategy = strategy
        self.elevators: list[Elevator] = []

    def request_elevator(self, floor: int) -> Elevator:
        return self.strategy.select_elevator(self.elevators, floor)
