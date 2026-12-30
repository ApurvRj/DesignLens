from __future__ import annotations

import contextvars
import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger("designlens.llm")

_llm_used_var: contextvars.ContextVar[bool] = contextvars.ContextVar("designlens_llm_used", default=False)


def reset_llm_tracker() -> contextvars.Token[bool]:
    """Reset per-request live-LLM usage tracker."""
    return _llm_used_var.set(False)


def was_live_llm_used() -> bool:
    """Return True only if a live Gemini call actually succeeded in this context."""
    return bool(_llm_used_var.get())

from app.config import settings
from app.models import (
    DesignPatternMatch,
    EntitySpec,
    FieldSpec,
    MethodSpec,
    RelationshipSpec,
    SolidFinding,
)


def sanitize_identifier(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name.strip())
    if not cleaned:
        return "Entity"
    if cleaned[0].isdigit():
        cleaned = f"E{cleaned}"
    return cleaned[0].upper() + cleaned[1:]


class DesignLLMClient:
    """Gemini client with a domain-intelligent local fallback when no API key is configured."""

    def __init__(self) -> None:
        self.api_key = settings.gemini_api_key
        self.model = settings.gemini_model

    @property
    def is_live_llm(self) -> bool:
        return bool(self.api_key)

    def generate_json(self, system_prompt: str, user_prompt: str) -> Optional[dict[str, Any]]:
        if not self.api_key:
            return None
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore

            client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=25000),
            )
            resp = client.models.generate_content(
                model=self.model,
                contents=f"{system_prompt}\n\n{user_prompt}",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )
            text = (resp.text or "").strip()
            if not text:
                return None
            if text.startswith("```"):
                text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
                text = re.sub(r"\s*```$", "", text)
            parsed = json.loads(text)
            _llm_used_var.set(True)
            return parsed
        except Exception as exc:
            logger.warning("Gemini generate_json failed (%s): %s", self.model, exc)
            return None

    def generate_text(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        if not self.api_key:
            return None
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore

            client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=25000),
            )
            resp = client.models.generate_content(
                model=self.model,
                contents=f"{system_prompt}\n\n{user_prompt}",
            )
            out = (resp.text or "").strip() or None
            if out is not None:
                _llm_used_var.set(True)
            return out
        except Exception as exc:
            logger.warning("Gemini generate_text failed (%s): %s", self.model, exc)
            return None


# ---------------------------------------------------------------------------
# Curated Domain Blueprints + General Requirement Extractor (Local Fallback)
# ---------------------------------------------------------------------------

def _e(
    name: str,
    kind: str = "class",
    fields: Optional[list[tuple[str, str, str]]] = None,
    methods: Optional[list[tuple[str, list[str], str, bool]]] = None,
    desc: str = "",
) -> EntitySpec:
    stereotype = ""
    if kind == "interface":
        stereotype = "interface"
    elif kind == "abstract":
        stereotype = "abstract"
    elif kind == "enum":
        stereotype = "enumeration"
    return EntitySpec(
        name=name,
        kind=kind,  # type: ignore[arg-type]
        stereotype=stereotype,
        fields=[FieldSpec(name=n, type_hint=t, visibility=v) for (n, t, v) in (fields or [])],  # type: ignore[arg-type]
        methods=[
            MethodSpec(name=m, params=p, return_type=r, visibility="+", is_abstract=abs_flag)
            for (m, p, r, abs_flag) in (methods or [])
        ],
        description=desc,
        source_origin="requirement",
    )


def _r(
    src: str,
    tgt: str,
    rel_type: str,
    label: str = "",
    sc: str = "",
    tc: str = "",
) -> RelationshipSpec:
    return RelationshipSpec(
        source=src,
        target=tgt,
        rel_type=rel_type,  # type: ignore[arg-type]
        label=label,
        source_cardinality=sc,
        target_cardinality=tc,
    )


def local_blueprint_for_requirement(
    requirement: str,
) -> Optional[tuple[str, list[EntitySpec], list[RelationshipSpec]]]:
    req = requirement.lower()

    if "parking" in req:
        entities = [
            _e("VehicleType", "enum", [("MOTORCYCLE", "VehicleType", "+"), ("CAR", "VehicleType", "+"), ("TRUCK", "VehicleType", "+")], desc="Supported vehicle sizes"),
            _e("SpotType", "enum", [("COMPACT", "SpotType", "+"), ("LARGE", "SpotType", "+"), ("HANDICAPPED", "SpotType", "+")], desc="Parking spot categories"),
            _e("Vehicle", "class", [("licensePlate", "str", "-"), ("vehicleType", "VehicleType", "-")], [("getType", [], "VehicleType", False)], "Represents a parked vehicle"),
            _e("ParkingSpot", "class", [("spotId", "str", "-"), ("spotType", "SpotType", "-"), ("isOccupied", "bool", "-"), ("parkedVehicle", "Vehicle", "-")], [("assignVehicle", ["v: Vehicle"], "bool", False), ("removeVehicle", [], "void", False), ("isAvailable", [], "bool", False)], "Individual parking bay"),
            _e("ParkingFloor", "class", [("floorNumber", "int", "-"), ("spots", "List~ParkingSpot~", "-")], [("findAvailableSpot", ["vType: VehicleType"], "ParkingSpot", False), ("getFreeCount", [], "int", False)], "Manages spots on one level"),
            _e("Ticket", "class", [("ticketId", "str", "-"), ("entryTime", "datetime", "-"), ("spot", "ParkingSpot", "-"), ("vehicle", "Vehicle", "-"), ("amountPaid", "float", "-")], [("markPaid", ["amount: float"], "void", False)], "Issued upon vehicle entry"),
            _e("PricingStrategy", "interface", [], [("calculateFee", ["ticket: Ticket", "exitTime: datetime"], "float", True)], "Pluggable fee calculation contract"),
            _e("HourlyPricingStrategy", "class", [("hourlyRate", "float", "-")], [("calculateFee", ["ticket: Ticket", "exitTime: datetime"], "float", False)], "Calculates fee by elapsed hours"),
            _e("FlatPricingStrategy", "class", [("flatRate", "float", "-")], [("calculateFee", ["ticket: Ticket", "exitTime: datetime"], "float", False)], "Charges a fixed daily rate"),
            _e("EntryGate", "class", [("gateId", "str", "-")], [("generateTicket", ["vehicle: Vehicle"], "Ticket", False)], "Entry gate terminal"),
            _e("ExitGate", "class", [("gateId", "str", "-"), ("pricingStrategy", "PricingStrategy", "-")], [("processExit", ["ticket: Ticket"], "float", False)], "Exit gate payment processor"),
            _e("ParkingLot", "class", [("name", "str", "-"), ("floors", "List~ParkingFloor~", "-"), ("entryGates", "List~EntryGate~", "-"), ("exitGates", "List~ExitGate~", "-")], [("parkVehicle", ["vehicle: Vehicle"], "Ticket", False), ("unparkVehicle", ["ticket: Ticket"], "float", False)], "Root parking facility coordinator"),
        ]
        rels = [
            _r("ParkingLot", "ParkingFloor", "composition", "contains", "1", "1..*"),
            _r("ParkingFloor", "ParkingSpot", "composition", "manages", "1", "1..*"),
            _r("ParkingLot", "EntryGate", "composition", "has", "1", "1..*"),
            _r("ParkingLot", "ExitGate", "composition", "has", "1", "1..*"),
            _r("ParkingSpot", "Vehicle", "aggregation", "holds", "1", "0..1"),
            _r("Ticket", "Vehicle", "association", "for", "0..*", "1"),
            _r("Ticket", "ParkingSpot", "association", "reserves", "0..*", "1"),
            _r("HourlyPricingStrategy", "PricingStrategy", "realization"),
            _r("FlatPricingStrategy", "PricingStrategy", "realization"),
            _r("ExitGate", "PricingStrategy", "aggregation", "uses", "1", "1"),
            _r("EntryGate", "Ticket", "dependency", "issues"),
            _r("Vehicle", "VehicleType", "association"),
            _r("ParkingSpot", "SpotType", "association"),
        ]
        return "Parking Lot System", entities, rels

    if "elevator" in req:
        entities = [
            _e("Direction", "enum", [("UP", "Direction", "+"), ("DOWN", "Direction", "+"), ("IDLE", "Direction", "+")], desc="Elevator travel direction"),
            _e("ElevatorState", "interface", [], [("move", ["elevator: Elevator", "targetFloor: int"], "void", True), ("stop", ["elevator: Elevator"], "void", True)], "State contract for elevator behavior"),
            _e("IdleState", "class", [], [("move", ["elevator: Elevator", "targetFloor: int"], "void", False), ("stop", ["elevator: Elevator"], "void", False)], "Elevator waiting for requests"),
            _e("MovingState", "class", [], [("move", ["elevator: Elevator", "targetFloor: int"], "void", False), ("stop", ["elevator: Elevator"], "void", False)], "Elevator actively traveling"),
            _e("ElevatorObserver", "interface", [], [("onFloorChanged", ["elevatorId: int", "floor: int"], "void", True)], "Observer for floor updates"),
            _e("DisplayPanel", "class", [("floor", "int", "-")], [("onFloorChanged", ["elevatorId: int", "floor: int"], "void", False)], "Shows elevator floor & direction"),
            _e("ButtonPanel", "class", [("floor", "int", "-")], [("pressButton", ["direction: Direction"], "void", False)], "Internal/external call buttons"),
            _e("Elevator", "class", [("id", "int", "-"), ("currentFloor", "int", "-"), ("direction", "Direction", "-"), ("state", "ElevatorState", "-"), ("observers", "List~ElevatorObserver~", "-")], [("moveTo", ["floor: int"], "void", False), ("attachObserver", ["obs: ElevatorObserver"], "void", False)], "Individual elevator car"),
            _e("SchedulingStrategy", "interface", [], [("selectElevator", ["elevators: List~Elevator~", "floor: int", "dir: Direction"], "Elevator", True)], "Elevator dispatch algorithm"),
            _e("NearestElevatorStrategy", "class", [], [("selectElevator", ["elevators: List~Elevator~", "floor: int", "dir: Direction"], "Elevator", False)], "Picks closest eligible elevator"),
            _e("ElevatorController", "class", [("elevators", "List~Elevator~", "-"), ("strategy", "SchedulingStrategy", "-")], [("requestElevator", ["floor: int", "dir: Direction"], "Elevator", False), ("step", [], "void", False)], "Dispatches requests across elevators"),
        ]
        rels = [
            _r("ElevatorController", "Elevator", "composition", "controls", "1", "1..*"),
            _r("ElevatorController", "SchedulingStrategy", "aggregation", "uses", "1", "1"),
            _r("NearestElevatorStrategy", "SchedulingStrategy", "realization"),
            _r("Elevator", "ElevatorState", "composition", "state", "1", "1"),
            _r("IdleState", "ElevatorState", "realization"),
            _r("MovingState", "ElevatorState", "realization"),
            _r("Elevator", "ElevatorObserver", "aggregation", "notifies", "1", "0..*"),
            _r("DisplayPanel", "ElevatorObserver", "realization"),
            _r("Elevator", "ButtonPanel", "composition", "contains", "1", "1"),
            _r("Elevator", "Direction", "association"),
        ]
        return "Elevator Control System", entities, rels

    if "bookmyshow" in req or "movie" in req or "ticket booking" in req:
        entities = [
            _e("SeatStatus", "enum", [("AVAILABLE", "SeatStatus", "+"), ("LOCKED", "SeatStatus", "+"), ("BOOKED", "SeatStatus", "+")], desc="Seat reservation status"),
            _e("User", "class", [("userId", "str", "-"), ("name", "str", "-"), ("email", "str", "-")], [("getEmail", [], "str", False)], "Customer booking tickets"),
            _e("Movie", "class", [("movieId", "str", "-"), ("title", "str", "-"), ("durationMins", "int", "-")], [], "Movie metadata"),
            _e("Theater", "class", [("theaterId", "str", "-"), ("name", "str", "-"), ("screens", "List~Screen~", "-")], [("getShows", [], "List~Show~", False)], "Cinema venue"),
            _e("Screen", "class", [("screenId", "str", "-"), ("seats", "List~Seat~", "-")], [("getAvailableSeats", [], "List~Seat~", False)], "Auditorium screen"),
            _e("Seat", "class", [("seatId", "str", "-"), ("row", "str", "-"), ("price", "float", "-")], [], "Physical seat"),
            _e("Show", "class", [("showId", "str", "-"), ("movie", "Movie", "-"), ("screen", "Screen", "-"), ("startTime", "datetime", "-")], [("getSeatStatuses", [], "dict", False)], "Scheduled movie screening"),
            _e("SeatLockManager", "class", [("locks", "dict", "-"), ("ttlSeconds", "int", "-")], [("lockSeats", ["show: Show", "seats: List~Seat~", "user: User"], "bool", False), ("releaseExpiredLocks", [], "void", False)], "Prevents double booking with TTL locks"),
            _e("PaymentStrategy", "interface", [], [("pay", ["amount: float"], "bool", True)], "Payment method abstraction"),
            _e("CardPaymentStrategy", "class", [], [("pay", ["amount: float"], "bool", False)], "Credit/debit card payment"),
            _e("NotificationObserver", "interface", [], [("notify", ["user: User", "booking: Booking"], "void", True)], "Booking confirmation listener"),
            _e("EmailNotifier", "class", [], [("notify", ["user: User", "booking: Booking"], "void", False)], "Sends email tickets"),
            _e("Booking", "class", [("bookingId", "str", "-"), ("user", "User", "-"), ("show", "Show", "-"), ("seats", "List~Seat~", "-"), ("totalAmount", "float", "-")], [("confirm", [], "void", False), ("cancel", [], "void", False)], "Confirmed reservation"),
            _e("BookingService", "class", [("lockManager", "SeatLockManager", "-"), ("paymentStrategy", "PaymentStrategy", "-"), ("observers", "List~NotificationObserver~", "-")], [("createBooking", ["user: User", "show: Show", "seats: List~Seat~"], "Booking", False)], "Facade orchestrating lock, payment, and alerts"),
        ]
        rels = [
            _r("Theater", "Screen", "composition", "has", "1", "1..*"),
            _r("Screen", "Seat", "composition", "contains", "1", "1..*"),
            _r("Show", "Movie", "association", "plays", "0..*", "1"),
            _r("Show", "Screen", "association", "hostedIn", "0..*", "1"),
            _r("Booking", "User", "association", "belongsTo", "0..*", "1"),
            _r("Booking", "Show", "association", "forShow", "0..*", "1"),
            _r("Booking", "Seat", "aggregation", "reserves", "1", "1..*"),
            _r("BookingService", "SeatLockManager", "aggregation", "uses", "1", "1"),
            _r("BookingService", "PaymentStrategy", "aggregation", "paysVia", "1", "1"),
            _r("CardPaymentStrategy", "PaymentStrategy", "realization"),
            _r("BookingService", "NotificationObserver", "aggregation", "notifies", "1", "0..*"),
            _r("EmailNotifier", "NotificationObserver", "realization"),
            _r("BookingService", "Booking", "dependency", "creates"),
            _r("Seat", "SeatStatus", "association"),
        ]
        return "Movie Ticket Booking System", entities, rels

    if "vending" in req:
        entities = [
            _e("Item", "class", [("code", "str", "-"), ("name", "str", "-"), ("price", "float", "-")], [], "Sellable product"),
            _e("InventoryShelf", "class", [("shelfCode", "str", "-"), ("item", "Item", "-"), ("quantity", "int", "-")], [("isAvailable", [], "bool", False), ("dispenseOne", [], "Item", False)], "Tracks stock for an item"),
            _e("VendingState", "interface", [], [("insertCoin", ["vm: VendingMachine", "amount: float"], "void", True), ("selectItem", ["vm: VendingMachine", "code: str"], "void", True), ("dispense", ["vm: VendingMachine"], "Item", True), ("refund", ["vm: VendingMachine"], "float", True)], "State machine contract"),
            _e("IdleState", "class", [], [("insertCoin", ["vm: VendingMachine", "amount: float"], "void", False), ("selectItem", ["vm: VendingMachine", "code: str"], "void", False), ("dispense", ["vm: VendingMachine"], "Item", False), ("refund", ["vm: VendingMachine"], "float", False)], "Awaiting payment"),
            _e("HasMoneyState", "class", [], [("insertCoin", ["vm: VendingMachine", "amount: float"], "void", False), ("selectItem", ["vm: VendingMachine", "code: str"], "void", False), ("dispense", ["vm: VendingMachine"], "Item", False), ("refund", ["vm: VendingMachine"], "float", False)], "Payment inserted"),
            _e("DispensingState", "class", [], [("insertCoin", ["vm: VendingMachine", "amount: float"], "void", False), ("selectItem", ["vm: VendingMachine", "code: str"], "void", False), ("dispense", ["vm: VendingMachine"], "Item", False), ("refund", ["vm: VendingMachine"], "float", False)], "Dispensing product and change"),
            _e("VendingMachine", "class", [("state", "VendingState", "-"), ("balance", "float", "-"), ("shelves", "List~InventoryShelf~", "-")], [("setState", ["state: VendingState"], "void", False), ("insertCoin", ["amount: float"], "void", False), ("selectItem", ["code: str"], "void", False)], "Vending machine context"),
        ]
        rels = [
            _r("VendingMachine", "InventoryShelf", "composition", "holds", "1", "1..*"),
            _r("InventoryShelf", "Item", "aggregation", "stocks", "1", "0..1"),
            _r("VendingMachine", "VendingState", "composition", "currentState", "1", "1"),
            _r("IdleState", "VendingState", "realization"),
            _r("HasMoneyState", "VendingState", "realization"),
            _r("DispensingState", "VendingState", "realization"),
        ]
        return "Vending Machine System", entities, rels

    if "atm" in req:
        entities = [
            _e("Card", "class", [("cardNumber", "str", "-"), ("expiry", "str", "-"), ("pinHash", "str", "-")], [("verifyPin", ["pin: str"], "bool", False)], "Bank debit card"),
            _e("Account", "class", [("accountId", "str", "-"), ("balance", "float", "-")], [("debit", ["amount: float"], "bool", False), ("getBalance", [], "float", False)], "Customer bank account"),
            _e("ATMState", "interface", [], [("insertCard", ["atm: ATM", "card: Card"], "void", True), ("authenticate", ["atm: ATM", "pin: str"], "bool", True), ("withdraw", ["atm: ATM", "amount: float"], "bool", True)], "ATM session lifecycle"),
            _e("IdleATMState", "class", [], [("insertCard", ["atm: ATM", "card: Card"], "void", False), ("authenticate", ["atm: ATM", "pin: str"], "bool", False), ("withdraw", ["atm: ATM", "amount: float"], "bool", False)], "Waiting for card"),
            _e("AuthenticatedState", "class", [], [("insertCard", ["atm: ATM", "card: Card"], "void", False), ("authenticate", ["atm: ATM", "pin: str"], "bool", False), ("withdraw", ["atm: ATM", "amount: float"], "bool", False)], "Ready for transactions"),
            _e("CashDispenser", "abstract", [("nextDispenser", "CashDispenser", "#"), ("denomination", "int", "#")], [("setNext", ["next: CashDispenser"], "void", False), ("dispense", ["amount: int"], "void", True)], "Chain of responsibility cash handler"),
            _e("Note2000Dispenser", "class", [], [("dispense", ["amount: int"], "void", False)], "Dispenses 2000 notes"),
            _e("Note500Dispenser", "class", [], [("dispense", ["amount: int"], "void", False)], "Dispenses 500 notes"),
            _e("Transaction", "class", [("txId", "str", "-"), ("amount", "float", "-"), ("timestamp", "datetime", "-")], [], "Audit record"),
            _e("ATM", "class", [("state", "ATMState", "-"), ("dispenserChain", "CashDispenser", "-"), ("currentCard", "Card", "-")], [("withdrawCash", ["amount: int"], "bool", False), ("checkBalance", [], "float", False)], "ATM machine coordinator"),
        ]
        rels = [
            _r("Card", "Account", "association", "linkedTo", "1..*", "1"),
            _r("ATM", "ATMState", "composition", "state", "1", "1"),
            _r("IdleATMState", "ATMState", "realization"),
            _r("AuthenticatedState", "ATMState", "realization"),
            _r("ATM", "CashDispenser", "composition", "uses", "1", "1"),
            _r("Note2000Dispenser", "CashDispenser", "inheritance"),
            _r("Note500Dispenser", "CashDispenser", "inheritance"),
            _r("ATM", "Card", "aggregation", "reads", "1", "0..1"),
            _r("ATM", "Transaction", "dependency", "logs"),
        ]
        return "ATM System", entities, rels

    if "library" in req:
        entities = [
            _e("BookStatus", "enum", [("AVAILABLE", "BookStatus", "+"), ("LOANED", "BookStatus", "+"), ("RESERVED", "BookStatus", "+")], desc="Physical copy state"),
            _e("Book", "class", [("isbn", "str", "-"), ("title", "str", "-"), ("author", "str", "-")], [], "Book catalog entry"),
            _e("BookItem", "class", [("barcode", "str", "-"), ("book", "Book", "-"), ("status", "BookStatus", "-")], [("checkout", [], "bool", False), ("checkin", [], "void", False)], "Physical shelf copy"),
            _e("Member", "class", [("memberId", "str", "-"), ("name", "str", "-"), ("activeLoans", "List~Loan~", "-")], [("borrowBook", ["item: BookItem"], "Loan", False), ("returnBook", ["loan: Loan"], "float", False)], "Library patron"),
            _e("Loan", "class", [("loanId", "str", "-"), ("item", "BookItem", "-"), ("dueDate", "date", "-")], [("isOverdue", [], "bool", False)], "Borrowing record"),
            _e("FineStrategy", "interface", [], [("calculateFine", ["overdueDays: int"], "float", True)], "Late fee policy"),
            _e("DailyFineStrategy", "class", [("ratePerDay", "float", "-")], [("calculateFine", ["overdueDays: int"], "float", False)], "Per-day late fee"),
            _e("Catalog", "class", [("items", "List~BookItem~", "-")], [("searchByTitle", ["title: str"], "List~BookItem~", False)], "Searchable book inventory"),
            _e("Library", "class", [("catalog", "Catalog", "-"), ("fineStrategy", "FineStrategy", "-")], [("issueBook", ["member: Member", "barcode: str"], "Loan", False)], "Library facade"),
        ]
        rels = [
            _r("BookItem", "Book", "association", "copyOf", "1..*", "1"),
            _r("Catalog", "BookItem", "composition", "indexes", "1", "0..*"),
            _r("Member", "Loan", "aggregation", "holds", "1", "0..*"),
            _r("Loan", "BookItem", "association", "tracks", "0..*", "1"),
            _r("Library", "Catalog", "composition", "owns", "1", "1"),
            _r("Library", "FineStrategy", "aggregation", "applies", "1", "1"),
            _r("DailyFineStrategy", "FineStrategy", "realization"),
            _r("BookItem", "BookStatus", "association"),
        ]
        return "Library Management System", entities, rels

    if "splitwise" in req or "expense" in req:
        entities = [
            _e("SplitType", "enum", [("EQUAL", "SplitType", "+"), ("EXACT", "SplitType", "+"), ("PERCENT", "SplitType", "+")], desc="Expense split mode"),
            _e("User", "class", [("userId", "str", "-"), ("name", "str", "-"), ("email", "str", "-")], [], "Group participant"),
            _e("Split", "abstract", [("user", "User", "#"), ("amount", "float", "#")], [("getAmount", [], "float", False)], "Share owed by one user"),
            _e("EqualSplit", "class", [], [], "Equal share"),
            _e("ExactSplit", "class", [], [], "Fixed amount share"),
            _e("SplitStrategy", "interface", [], [("validateAndCompute", ["total: float", "splits: List~Split~"], "bool", True)], "Split calculation rule"),
            _e("Expense", "class", [("expenseId", "str", "-"), ("paidBy", "User", "-"), ("amount", "float", "-"), ("splits", "List~Split~", "-")], [("validate", [], "bool", False)], "Recorded shared expense"),
            _e("Group", "class", [("groupId", "str", "-"), ("members", "List~User~", "-"), ("expenses", "List~Expense~", "-")], [("addExpense", ["expense: Expense"], "void", False)], "Expense sharing group"),
            _e("ExpenseService", "class", [("groups", "List~Group~", "-"), ("balances", "dict", "-")], [("settleUp", ["fromUser: User", "toUser: User", "amount: float"], "void", False)], "Maintains net balances"),
        ]
        rels = [
            _r("EqualSplit", "Split", "inheritance"),
            _r("ExactSplit", "Split", "inheritance"),
            _r("Split", "User", "association", "owedBy", "0..*", "1"),
            _r("Expense", "Split", "composition", "dividesInto", "1", "1..*"),
            _r("Expense", "User", "association", "paidBy", "0..*", "1"),
            _r("Group", "User", "aggregation", "members", "0..*", "1..*"),
            _r("Group", "Expense", "composition", "tracks", "1", "0..*"),
            _r("ExpenseService", "Group", "aggregation", "manages", "1", "0..*"),
            _r("ExpenseService", "SplitStrategy", "dependency", "validatesWith"),
        ]
        return "Expense Sharing System (Splitwise)", entities, rels

    return None


def local_extract_generic(requirement: str) -> tuple[str, list[EntitySpec], list[RelationshipSpec]]:
    """Heuristic requirement-to-LLD extractor for arbitrary requirements."""
    # Extract capitalized domain words or frequent meaningful nouns
    raw_words = re.findall(r"[A-Za-z][A-Za-z0-9_]+", requirement)
    stop = {
        "design", "build", "create", "make", "system", "application", "service",
        "support", "supporting", "with", "that", "from", "into", "using", "multiple",
        "flexible", "handle", "handling", "manage", "management", "should", "must",
        "where", "which", "when", "their", "them", "they", "have", "each", "also",
        "users", "allow", "allows", "based", "and", "the", "for", "can", "will",
    }
    candidates: list[str] = []
    seen: set[str] = set()
    for w in raw_words:
        wl = w.lower()
        if len(wl) < 3 or wl in stop:
            continue
        singular = wl[:-1] if wl.endswith("s") and not wl.endswith("ss") and len(wl) > 4 else wl
        pascal = singular.capitalize()
        if pascal.lower() not in seen:
            seen.add(pascal.lower())
            candidates.append(pascal)

    core_names = candidates[:5] if candidates else ["DomainEntity", "Request", "Record"]
    manager_name = f"{core_names[0]}Service"
    repo_name = f"{core_names[0]}Repository"

    entities: list[EntitySpec] = [
        _e(
            repo_name,
            "interface",
            [],
            [
                ("save", [f"item: {core_names[0]}"], "void", True),
                ("findById", ["id: str"], core_names[0], True),
            ],
            f"Persistence abstraction for {core_names[0]}",
        ),
        _e(
            manager_name,
            "class",
            [("repository", repo_name, "-")],
            [
                ("process", [f"item: {core_names[0]}"], "bool", False),
                ("getById", ["id: str"], core_names[0], False),
            ],
            f"Orchestrates {core_names[0]} workflows",
        ),
    ]

    rels: list[RelationshipSpec] = [
        _r(manager_name, repo_name, "aggregation", "uses", "1", "1"),
    ]

    for idx, cname in enumerate(core_names):
        ent = _e(
            cname,
            "class",
            [("id", "str", "-"), ("status", "str", "-")],
            [("validate", [], "bool", False)],
            f"Domain entity derived from requirement: {cname}",
        )
        entities.append(ent)
        if idx == 0:
            rels.append(_r(manager_name, cname, "dependency", "manages"))
        else:
            rels.append(_r(core_names[0], cname, "association", "relatesTo", "1", "0..*"))

    title = " ".join(core_names[:3]) + " System"
    return title, entities, rels
