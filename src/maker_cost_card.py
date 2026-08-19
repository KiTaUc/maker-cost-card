"""Локальный калькулятор себестоимости малосерийного изделия."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping


MONEY = Decimal("0.01")


def decimal(value: Any, field: str, *, nonnegative: bool = True) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"Поле {field} должно быть числом") from error
    if not result.is_finite() or (nonnegative and result < 0):
        raise ValueError(f"Поле {field} должно быть неотрицательным конечным числом")
    return result


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


def calculate_material(material: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(material, Mapping):
        raise ValueError("Каждый материал должен быть JSON-объектом")
    name = str(material.get("name") or "").strip()
    if not name:
        raise ValueError("У материала требуется name")
    purchase_price = decimal(material.get("purchase_price"), "purchase_price")
    purchase_quantity = decimal(material.get("purchase_quantity"), "purchase_quantity")
    used_per_unit = decimal(material.get("used_per_unit"), "used_per_unit")
    waste_percent = decimal(material.get("waste_percent", 0), "waste_percent")
    if purchase_quantity <= 0:
        raise ValueError("purchase_quantity должна быть больше нуля")
    unit_price = purchase_price / purchase_quantity
    effective_usage = used_per_unit * (Decimal("1") + waste_percent / Decimal("100"))
    return {
        "name": name,
        "unit_price": money(unit_price),
        "effective_usage": effective_usage,
        "cost_per_unit": money(unit_price * effective_usage),
    }


def calculate_card(source: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(source, Mapping):
        raise ValueError("Входные данные должны быть JSON-объектом")
    product = str(source.get("product") or "").strip()
    if not product:
        raise ValueError("Укажите product")
    currency = str(source.get("currency") or "RUB").strip().upper()
    batch_size = decimal(source.get("batch_size", 1), "batch_size")
    if batch_size <= 0 or batch_size != batch_size.to_integral_value():
        raise ValueError("batch_size должна быть положительным целым числом")
    materials_raw = source.get("materials")
    if not isinstance(materials_raw, list) or not materials_raw:
        raise ValueError("Требуется непустой массив materials")
    materials = [calculate_material(item) for item in materials_raw]
    material_cost = sum((item["cost_per_unit"] for item in materials), Decimal("0"))
    labor = source.get("labor", {})
    if not isinstance(labor, Mapping):
        raise ValueError("labor должен быть JSON-объектом")
    hours = decimal(labor.get("hours_per_unit", 0), "labor.hours_per_unit")
    hourly_rate = decimal(labor.get("hourly_rate", 0), "labor.hourly_rate")
    labor_cost = money(hours * hourly_rate)
    packaging_cost = decimal(source.get("packaging_per_unit", 0), "packaging_per_unit")
    direct_cost = material_cost + labor_cost + packaging_cost
    overhead_percent = decimal(source.get("overhead_percent", 0), "overhead_percent")
    overhead_cost = money(direct_cost * overhead_percent / Decimal("100"))
    unit_cost = money(direct_cost + overhead_cost)
    strategy = str(source.get("price_strategy") or "margin").lower()
    target_percent = decimal(source.get("target_percent", 0), "target_percent")
    if strategy == "margin":
        if target_percent >= 100:
            raise ValueError("Для стратегии margin target_percent должен быть меньше 100")
        suggested_price = money(unit_cost / (Decimal("1") - target_percent / Decimal("100")))
    elif strategy == "markup":
        suggested_price = money(unit_cost * (Decimal("1") + target_percent / Decimal("100")))
    else:
        raise ValueError("price_strategy должна быть margin или markup")
    return {
        "product": product,
        "currency": currency,
        "batch_size": int(batch_size),
        "price_strategy": strategy,
        "target_percent": target_percent,
        "materials": materials,
        "unit": {
            "materials": money(material_cost),
            "labor": labor_cost,
            "packaging": money(packaging_cost),
            "overhead": overhead_cost,
            "cost": unit_cost,
            "suggested_price": suggested_price,
            "gross_profit": money(suggested_price - unit_cost),
        },
        "batch": {
            "cost": money(unit_cost * batch_size),
            "suggested_revenue": money(suggested_price * batch_size),
            "gross_profit": money((suggested_price - unit_cost) * batch_size),
        },
    }


def serialise(card: Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(card, Decimal):
        return format(card, "f")
    if isinstance(card, dict):
        return {key: serialise(value) for key, value in card.items()}
    if isinstance(card, list):
        return [serialise(item) for item in card]
    return card


def render_markdown(card: Mapping[str, Any]) -> str:
    unit = card["unit"]
    batch = card["batch"]
    currency = card["currency"]
    strategy = "маржа" if card["price_strategy"] == "margin" else "наценка"
    amount = lambda value: f"{money(value)} {currency}"
    lines = [
        f"# Карта себестоимости: {card['product']}",
        "",
        f"Партия: **{card['batch_size']} шт.** Целевая стратегия: **{strategy} {card['target_percent']}%**.",
        "",
        "## Материалы на одно изделие",
        "",
        "| Материал | Цена единицы | Фактический расход | Стоимость |",
        "| --- | ---: | ---: | ---: |",
    ]
    for material in card["materials"]:
        lines.append(f"| {material['name']} | {amount(material['unit_price'])} | {material['effective_usage']} | {amount(material['cost_per_unit'])} |")
    lines.extend([
        "",
        "## Итог на одно изделие",
        "",
        f"- Материалы: **{amount(unit['materials'])}**",
        f"- Труд: **{amount(unit['labor'])}**",
        f"- Упаковка: **{amount(unit['packaging'])}**",
        f"- Накладные расходы: **{amount(unit['overhead'])}**",
        f"- Себестоимость: **{amount(unit['cost'])}**",
        f"- Расчётная цена: **{amount(unit['suggested_price'])}**",
        f"- Валовая прибыль: **{amount(unit['gross_profit'])}**",
        "",
        "## Итог по партии",
        "",
        f"- Себестоимость партии: **{amount(batch['cost'])}**",
        f"- Расчётная выручка: **{amount(batch['suggested_revenue'])}**",
        f"- Валовая прибыль партии: **{amount(batch['gross_profit'])}**",
    ])
    return "\n".join(lines) + "\n"


def load_source(path: str | Path) -> Mapping[str, Any]:
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"Не удалось прочитать файл: {source}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"Некорректный JSON: строка {error.lineno}, столбец {error.colno}") from error
    if not isinstance(data, Mapping):
        raise ValueError("Корневой JSON должен быть объектом")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Рассчитывает локальную карту себестоимости малого изделия.")
    parser.add_argument("input", help="Путь к JSON-карте изделия")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Формат отчёта")
    parser.add_argument("--output", help="Путь для отчёта; по умолчанию stdout")
    args = parser.parse_args(argv)
    try:
        card = calculate_card(load_source(args.input))
        text = render_markdown(card) if args.format == "markdown" else json.dumps(serialise(card), ensure_ascii=False, indent=2) + "\n"
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    except ValueError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
