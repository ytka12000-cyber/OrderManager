"""Sample records for the desktop application's demonstration mode."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from .domain import LineRequest

if TYPE_CHECKING:
    from .service import OrderService


def populate_example(service: OrderService) -> None:
    """Create the example catalogs and order through the usual service methods."""
    customer = service.save_customer("ООО «Север»", "Красноярск, ул. Мира, 10",
                                     "+7 (391) 222-33-44", "Иван Петров")
    service.save_customer("ИП Смирнова", "Красноярск, ул. Ленина, 25",
                          "+7 913 555-01-02", "Анна Смирнова")
    paper = service.save_product("Бумага А4", "500 листов, 80 г/м²", "упак.", False, "350", True)
    service.save_product("Ручки синие", "Коробка из 50 штук", "кор.", False, "650", False)
    cable = service.save_product("Кабель сетевой", "Кабель UTP, категория 5e", "м", True, "32.50", True)
    courier = service.save_method("Курьер", "Доставка по городу", "1")
    freight = service.save_method("Транспортная компания", "Междугородняя доставка", "5")
    service.save_tariff(paper, courier, "400")
    service.save_tariff(paper, freight, "700")
    service.save_tariff(cable, courier, "300")
    service.create_order(customer, date.today().isoformat(), [
        LineRequest(paper, "20", courier, "400"), LineRequest(cable, "12.5"),
    ])
