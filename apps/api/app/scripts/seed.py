"""Seed a local/demo database with an organisation, users and a small catalogue.

Usage (from apps/api):
    SEED_DEMO_PASSWORD='choose-a-strong-one' uv run python -m app.scripts.seed

Passwords are never hard-coded: every demo account uses SEED_DEMO_PASSWORD. Refuses to
run in production. Safe to re-run (existing records are left alone).
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

# Load every model so foreign keys between modules (e.g. leads → orders) resolve.
import app.models_registry  # noqa: F401
from app.catalog.models import Category, Product, ProductPrice
from app.core.config import Settings, get_settings
from app.core.db import Database
from app.core.timeutil import utcnow
from app.crm.models import Customer, Lead, LeadActivity
from app.identity import bootstrap
from app.identity.models import User
from app.identity.passwords import PasswordService, password_problems
from app.identity.permissions import RoleName
from app.inventory.models import StockLevel, StockLocation, StockMovement
from app.scripts.knowledge_ingest import ingest_knowledge
from app.tenancy.numbering import next_document_number

DEMO_USERS = [
    ("admin@voltline.test", "Priya Nair", RoleName.ADMIN),
    ("sales@voltline.test", "Karthik Shenoy", RoleName.SALES_EXECUTIVE),
    ("tech@voltline.test", "Imran Pasha", RoleName.TECHNICIAN),
    ("tech2@voltline.test", "Suresh Kumar", RoleName.TECHNICIAN),
    ("customer@voltline.test", "Ravi Gowda", RoleName.CUSTOMER),
]

CATEGORIES: list[dict[str, Any]] = [
    {
        "slug": "solar",
        "name": "Solar",
        "description": "Rooftop solar kits and panels for homes and small businesses.",
        "spec_schema": [
            {
                "key": "capacity_kw",
                "label": "Capacity",
                "type": "number",
                "unit": "kW",
                "required": True,
                "filterable": True,
            },
            {
                "key": "system_type",
                "label": "System type",
                "type": "select",
                "options": ["On-grid", "Off-grid", "Hybrid", "Component"],
                "filterable": True,
            },
            {
                "key": "phase",
                "label": "Phase",
                "type": "select",
                "options": ["Single phase", "Three phase"],
                "filterable": True,
            },
            {"key": "panel_technology", "label": "Panel technology", "type": "text"},
        ],
    },
    {
        "slug": "cctv",
        "name": "CCTV",
        "description": "Camera kits, cameras and recorders.",
        "spec_schema": [
            {"key": "channels", "label": "Channels", "type": "number", "filterable": True},
            {
                "key": "resolution_mp",
                "label": "Resolution",
                "type": "number",
                "unit": "MP",
                "required": True,
                "filterable": True,
            },
            {"key": "night_vision", "label": "Night vision", "type": "boolean", "filterable": True},
            {"key": "storage_tb", "label": "Storage", "type": "number", "unit": "TB"},
            {"key": "audio", "label": "Audio recording", "type": "boolean", "filterable": True},
            {
                "key": "remote_viewing",
                "label": "Phone app viewing",
                "type": "boolean",
                "filterable": True,
            },
            {
                "key": "outdoor_rated",
                "label": "Outdoor (weatherproof) cameras",
                "type": "boolean",
                "filterable": True,
            },
        ],
    },
    {
        "slug": "purifier",
        "name": "Water purifiers",
        "description": "Purifiers for municipal, borewell and tanker water.",
        "spec_schema": [
            {
                "key": "technology",
                "label": "Technology",
                "type": "select",
                "options": ["RO", "RO+UV", "RO+UV+UF", "UV", "UF"],
                "required": True,
                "filterable": True,
            },
            {
                "key": "storage_litres",
                "label": "Storage",
                "type": "number",
                "unit": "L",
                "filterable": True,
            },
            {"key": "max_tds_ppm", "label": "Max input TDS", "type": "number", "unit": "ppm"},
            {
                "key": "annual_maintenance_inr",
                "label": "Yearly maintenance (filters and service)",
                "type": "number",
                "unit": "₹",
            },
        ],
    },
    {
        "slug": "services",
        "name": "Services",
        "description": "Installation add-ons and maintenance contracts.",
        "spec_schema": [],
    },
]

# sku, name, category, price, tax %, warranty months, installation (charge or None),
# low-stock alert level, opening stock (None = not stocked), specifications, description
PRODUCTS: list[tuple[Any, ...]] = [
    (
        "SOL-KIT-3KW",
        "3 kW on-grid solar kit",
        "solar",
        "185000.00",
        "12.00",
        60,
        "8000.00",
        2,
        6,
        {
            "capacity_kw": 3,
            "system_type": "On-grid",
            "phase": "Single phase",
            "panel_technology": "Mono PERC",
        },
        "Complete rooftop kit: six 540 W panels, 3 kW inverter, mounting structure and cabling.",
    ),
    (
        "SOL-KIT-5KW",
        "5 kW hybrid solar kit",
        "solar",
        "325000.00",
        "12.00",
        60,
        "12000.00",
        2,
        3,
        {
            "capacity_kw": 5,
            "system_type": "Hybrid",
            "phase": "Single phase",
            "panel_technology": "Mono PERC",
        },
        "Hybrid kit with battery backup support for areas with frequent power cuts.",
    ),
    (
        "SOL-KIT-10KW",
        "10 kW three-phase on-grid kit",
        "solar",
        "590000.00",
        "12.00",
        60,
        "20000.00",
        1,
        2,
        {
            "capacity_kw": 10,
            "system_type": "On-grid",
            "phase": "Three phase",
            "panel_technology": "Bifacial",
        },
        "For larger homes and small commercial roofs with three-phase supply.",
    ),
    (
        "SOL-PNL-540",
        "540 W mono PERC panel",
        "solar",
        "14500.00",
        "12.00",
        300,
        None,
        20,
        40,
        {"capacity_kw": 0.54, "system_type": "Component", "panel_technology": "Mono PERC"},
        "Single panel for extensions and replacements. 25-year performance warranty.",
    ),
    (
        "CCTV-KIT-4",
        "4-camera HD CCTV kit",
        "cctv",
        "24500.00",
        "18.00",
        12,
        "2500.00",
        3,
        10,
        {
            "channels": 4,
            "resolution_mp": 2,
            "night_vision": True,
            "storage_tb": 1,
            "audio": False,
            "remote_viewing": True,
        },
        "Four 2 MP cameras, 4-channel DVR, 1 TB storage and cabling for a typical home.",
    ),
    (
        "CCTV-KIT-8",
        "8-camera full-HD CCTV kit",
        "cctv",
        "46500.00",
        "18.00",
        12,
        "4500.00",
        2,
        4,
        {
            "channels": 8,
            "resolution_mp": 4,
            "night_vision": True,
            "storage_tb": 2,
            "audio": False,
            "remote_viewing": True,
        },
        "Eight 4 MP cameras and an 8-channel NVR for shops and larger homes.",
    ),
    (
        "CCTV-DOME-2MP",
        "2 MP indoor dome camera",
        "cctv",
        "2400.00",
        "18.00",
        12,
        None,
        5,
        3,
        {"channels": 1, "resolution_mp": 2, "night_vision": True, "remote_viewing": True},
        "Additional indoor camera for an existing system.",
    ),
    (
        "RO-UV-8L",
        "RO + UV purifier, 8 L",
        "purifier",
        "16900.00",
        "18.00",
        12,
        "0.00",
        4,
        15,
        {"technology": "RO+UV", "storage_litres": 8, "max_tds_ppm": 2000},
        "For borewell and tanker water with high dissolved solids.",
    ),
    (
        "RO-UV-UF-10L",
        "RO + UV + UF purifier, 10 L",
        "purifier",
        "21900.00",
        "18.00",
        12,
        "0.00",
        3,
        8,
        {"technology": "RO+UV+UF", "storage_litres": 10, "max_tds_ppm": 2500},
        "Three-stage purification with a larger tank for families.",
    ),
    (
        "UV-7L",
        "UV purifier, 7 L",
        "purifier",
        "9900.00",
        "18.00",
        12,
        "0.00",
        3,
        2,
        {"technology": "UV", "storage_litres": 7, "max_tds_ppm": 300},
        "For municipal water with low dissolved solids; keeps natural minerals.",
    ),
    # More choice for the recommendation wizard (step 6a).
    (
        "SOL-KIT-2KW",
        "2 kW on-grid solar kit",
        "solar",
        "128000.00",
        "12.00",
        60,
        "6000.00",
        2,
        4,
        {
            "capacity_kw": 2,
            "system_type": "On-grid",
            "phase": "Single phase",
            "panel_technology": "Mono PERC",
        },
        "Four 540 W panels and a 2 kW inverter for smaller homes (about 200 units a month).",
    ),
    (
        "SOL-KIT-4KW",
        "4 kW on-grid solar kit",
        "solar",
        "238000.00",
        "12.00",
        60,
        "9000.00",
        2,
        3,
        {
            "capacity_kw": 4,
            "system_type": "On-grid",
            "phase": "Single phase",
            "panel_technology": "TOPCon",
        },
        "High-efficiency TOPCon panels for homes using about 400 units a month.",
    ),
    (
        "SOL-KIT-3KW-HY",
        "3 kW hybrid solar kit with battery",
        "solar",
        "245000.00",
        "12.00",
        60,
        "10000.00",
        1,
        2,
        {
            "capacity_kw": 3,
            "system_type": "Hybrid",
            "phase": "Single phase",
            "panel_technology": "Mono PERC",
        },
        "Grid-connected with a lithium battery for about 4 hours of backup during cuts.",
    ),
    (
        "SOL-KIT-5KW-3P",
        "5 kW three-phase on-grid kit",
        "solar",
        "285000.00",
        "12.00",
        60,
        "12000.00",
        1,
        2,
        {
            "capacity_kw": 5,
            "system_type": "On-grid",
            "phase": "Three phase",
            "panel_technology": "Bifacial",
        },
        "Bifacial panels and a three-phase inverter for larger homes and shops.",
    ),
    (
        "SOL-KIT-2KW-OFF",
        "2 kW off-grid solar kit",
        "solar",
        "165000.00",
        "12.00",
        24,
        "8000.00",
        0,
        None,
        {
            "capacity_kw": 2,
            "system_type": "Off-grid",
            "phase": "Single phase",
            "panel_technology": "Polycrystalline",
        },
        "Battery-only system for farmhouses without a reliable grid. Made to order.",
    ),
    (
        "CCTV-KIT-2",
        "2-camera HD CCTV kit",
        "cctv",
        "13900.00",
        "18.00",
        12,
        "1500.00",
        3,
        6,
        {
            "channels": 2,
            "resolution_mp": 2,
            "night_vision": True,
            "storage_tb": 0.5,
            "audio": False,
            "remote_viewing": True,
        },
        "Two 2 MP cameras and a 2-channel recorder for a flat or a small shop.",
    ),
    (
        "CCTV-KIT-4-AUD",
        "4-camera 4 MP kit with audio",
        "cctv",
        "32500.00",
        "18.00",
        24,
        "2500.00",
        2,
        3,
        {
            "channels": 4,
            "resolution_mp": 4,
            "night_vision": True,
            "storage_tb": 2,
            "audio": True,
            "remote_viewing": True,
        },
        "Sharper 4 MP cameras with built-in microphones and a 2 TB recorder.",
    ),
    (
        "CCTV-KIT-16",
        "16-camera NVR kit",
        "cctv",
        "89000.00",
        "18.00",
        24,
        "9000.00",
        0,
        None,
        {
            "channels": 16,
            "resolution_mp": 4,
            "night_vision": True,
            "storage_tb": 4,
            "audio": True,
            "remote_viewing": True,
        },
        "For warehouses and large premises. Made to order.",
    ),
    (
        "RO-7L",
        "RO purifier, 7 L",
        "purifier",
        "12900.00",
        "18.00",
        12,
        "0.00",
        3,
        5,
        {"technology": "RO", "storage_litres": 7, "max_tds_ppm": 1500},
        "Basic reverse osmosis for hard water on a budget.",
    ),
    (
        "UF-6L",
        "Gravity UF purifier, 6 L (no electricity)",
        "purifier",
        "6900.00",
        "18.00",
        6,
        "0.00",
        2,
        4,
        {"technology": "UF", "storage_litres": 6, "max_tds_ppm": 300},
        "Works without power. For low-TDS municipal water only.",
    ),
    (
        "RO-UV-15L",
        "Commercial RO + UV purifier, 15 L",
        "purifier",
        "34000.00",
        "18.00",
        24,
        "0.00",
        0,
        None,
        {"technology": "RO+UV", "storage_litres": 15, "max_tds_ppm": 3000},
        "For offices, clinics and very hard water. Made to order.",
    ),
    (
        "AMC-PURIFIER",
        "Purifier annual maintenance contract",
        "services",
        "2999.00",
        "18.00",
        0,
        None,
        0,
        None,
        {},
        "Two service visits a year, filter and membrane checks, priority support.",
    ),
    (
        "SVC-SOLAR-CLEAN",
        "Solar panel cleaning visit",
        "services",
        "1499.00",
        "18.00",
        0,
        None,
        0,
        None,
        {},
        "One cleaning and inspection visit for up to 12 panels.",
    ),
]


# Routine maintenance after installation: sku -> (every N months, task).
MAINTENANCE: dict[str, tuple[int, str]] = {
    "SOL-KIT-3KW": (6, "Panel cleaning and inverter check"),
    "SOL-KIT-5KW": (6, "Panel cleaning, inverter and battery check"),
    "SOL-KIT-10KW": (6, "Panel cleaning and inverter check"),
    "CCTV-KIT-4": (12, "Camera, recorder and storage health check"),
    "CCTV-KIT-8": (12, "Camera, recorder and storage health check"),
    "RO-UV-8L": (6, "Filter and RO membrane check, replace if due"),
    "RO-UV-UF-10L": (6, "Filter and RO membrane check, replace if due"),
    "UV-7L": (6, "Filter and UV lamp check"),
    "SOL-KIT-2KW": (6, "Panel cleaning and inverter check"),
    "SOL-KIT-4KW": (6, "Panel cleaning and inverter check"),
    "SOL-KIT-3KW-HY": (6, "Panel cleaning, inverter and battery check"),
    "SOL-KIT-5KW-3P": (6, "Panel cleaning and inverter check"),
    "SOL-KIT-2KW-OFF": (6, "Panel cleaning, battery and charge controller check"),
    "CCTV-KIT-2": (12, "Camera, recorder and storage health check"),
    "CCTV-KIT-4-AUD": (12, "Camera, recorder and storage health check"),
    "CCTV-KIT-16": (12, "Camera, recorder and storage health check"),
    "RO-7L": (6, "Filter and RO membrane check, replace if due"),
    "UF-6L": (6, "UF membrane cleaning"),
    "RO-UV-15L": (6, "Filter and RO membrane check, replace if due"),
}

# name, phone, city, category, source, status, value, days since created, follow-up in days,
# contact days ago (None = never), owner ("sales" / None), requirements complete
DEMO_LEADS: list[tuple[Any, ...]] = [
    (
        "Anil Kumar",
        "+919845100001",
        "Mysuru",
        "solar",
        "referral",
        "site_survey",
        "320000",
        12,
        2,
        3,
        "sales",
        True,
    ),
    (
        "Lakshmi Rao",
        "+919845100002",
        "Mysuru",
        "purifier",
        "website",
        "new",
        "18000",
        1,
        1,
        None,
        None,
        False,
    ),
    (
        "Farhan Sheikh",
        "+919845100003",
        "Bengaluru",
        "cctv",
        "walk_in",
        "contacted",
        "46000",
        9,
        -2,
        9,
        "sales",
        False,
    ),
    (
        "Deepa Hegde",
        "+919845100004",
        "Mandya",
        "solar",
        "phone",
        "qualified",
        "185000",
        20,
        5,
        6,
        "sales",
        True,
    ),
    (
        "Suresh Gowda",
        "+919845100005",
        "Hassan",
        "solar",
        "recommendation",
        "quoted",
        "590000",
        30,
        1,
        2,
        "sales",
        True,
    ),
    (
        "Kavya Iyer",
        "+919845100006",
        "Mysuru",
        "cctv",
        "referral",
        "new",
        "24500",
        2,
        0,
        None,
        None,
        False,
    ),
    (
        "Mohammed Irfan",
        "+919845100007",
        "Bengaluru",
        "purifier",
        "phone",
        "contacted",
        "21900",
        18,
        -5,
        18,
        "sales",
        False,
    ),
    (
        "Pooja Shetty",
        "+919845100008",
        "Udupi",
        "solar",
        "website",
        "lost",
        "325000",
        40,
        None,
        25,
        "sales",
        True,
    ),
    (
        "Ramesh Naik",
        "+919845100009",
        "Chamarajanagar",
        "solar",
        "other",
        "qualified",
        "250000",
        70,
        3,
        30,
        "sales",
        False,
    ),
    (
        "Nithya Prakash",
        "+919845100010",
        "Mysuru",
        "purifier",
        "recommendation",
        "site_survey",
        "16900",
        6,
        4,
        1,
        "sales",
        True,
    ),
]


#: Attributes added for the recommender in Prompt 6 (outdoor rating, yearly running cost).
#: Applied on top of PRODUCTS; existing databases get them on the next seed (missing keys
#: only, never overwriting an edited value).
SPEC_ADDITIONS: dict[str, dict[str, Any]] = {
    "CCTV-KIT-2": {"outdoor_rated": True},
    "CCTV-KIT-4": {"outdoor_rated": True},
    "CCTV-KIT-4-AUD": {"outdoor_rated": True},
    "CCTV-KIT-8": {"outdoor_rated": True},
    "CCTV-KIT-16": {"outdoor_rated": True},
    "CCTV-DOME-2MP": {"outdoor_rated": False},
    "RO-7L": {"annual_maintenance_inr": 2500},
    "RO-UV-8L": {"annual_maintenance_inr": 3000},
    "RO-UV-UF-10L": {"annual_maintenance_inr": 3500},
    "UV-7L": {"annual_maintenance_inr": 1200},
    "UF-6L": {"annual_maintenance_inr": 800},
    "RO-UV-15L": {"annual_maintenance_inr": 6000},
}


async def seed() -> None:
    settings = get_settings()
    if settings.is_production:
        sys.exit("Refusing to seed demo data in production.")
    password = os.environ.get("SEED_DEMO_PASSWORD", "")
    problems = password_problems(password)
    if problems:
        sys.exit(f"Set SEED_DEMO_PASSWORD to a strong password first: {' '.join(problems)}")
    await seed_database(settings, password)
    report = await ingest_knowledge(settings)
    print("Seeded organisation, demo users, catalogue and demo leads.")
    print(f"Knowledge documents: {report.as_text()}.")
    print("Demo accounts:", ", ".join(email for email, _, _ in DEMO_USERS))


async def seed_database(settings: Settings, password: str) -> None:
    """Create or upgrade the demo organisation, users, catalogue, stock and leads (the
    checks on environment and password are the caller's)."""
    db = Database(settings)
    try:
        await _seed(db, PasswordService(settings), settings, password)
    finally:
        await db.dispose()


async def _seed(
    db: Database, passwords: PasswordService, settings: Settings, password: str
) -> None:
    async with db.session_factory() as session, session.begin():
        org = await bootstrap.ensure_organization(
            session, settings.default_organization_slug, "Voltline Demo"
        )
        for email, name, role in DEMO_USERS:
            exists = (
                await session.execute(
                    select(User).where(User.organization_id == org.id, User.email == email)
                )
            ).scalar_one_or_none()
            if exists:
                continue
            user = await bootstrap.create_user(
                session,
                passwords,
                organization_id=org.id,
                email=email,
                full_name=name,
                password=password,
                role=role,
            )
            if role is RoleName.CUSTOMER:
                session.add(
                    Customer(
                        organization_id=org.id,
                        user_id=user.id,
                        full_name=name,
                        email=email,
                        phone="+919845012345",
                    )
                )

        categories: dict[str, Category] = {}
        for spec in CATEGORIES:
            category = (
                await session.execute(
                    select(Category).where(
                        Category.organization_id == org.id, Category.slug == spec["slug"]
                    )
                )
            ).scalar_one_or_none()
            if category is None:
                category = Category(organization_id=org.id, slug=spec["slug"], name=spec["name"])
                session.add(category)
            # Fill in details added in later versions without overwriting edits.
            if not category.description:
                category.description = spec["description"]
            if not category.spec_schema:
                category.spec_schema = spec["spec_schema"]
            else:
                # add attributes introduced later; never change ones that exist
                known = {field["key"] for field in category.spec_schema}
                missing = [f for f in spec["spec_schema"] if f["key"] not in known]
                if missing:
                    category.spec_schema = [*category.spec_schema, *missing]
            await session.flush()
            categories[spec["slug"]] = category

        locations: list[StockLocation] = []
        for location_name, location_type in (
            ("Main warehouse", "warehouse"),
            ("Service van 1", "van"),
        ):
            location = (
                await session.execute(
                    select(StockLocation).where(
                        StockLocation.organization_id == org.id,
                        StockLocation.name == location_name,
                    )
                )
            ).scalar_one_or_none()
            if location is None:
                location = StockLocation(
                    organization_id=org.id, name=location_name, type=location_type
                )
                session.add(location)
                await session.flush()
            locations.append(location)
        warehouse = locations[0]

        for (
            sku,
            name,
            category_slug,
            price,
            tax,
            warranty,
            install,
            threshold,
            stock,
            specs,
            about,
        ) in PRODUCTS:
            specs = {**specs, **SPEC_ADDITIONS.get(sku, {})}
            product = (
                await session.execute(
                    select(Product).where(Product.organization_id == org.id, Product.sku == sku)
                )
            ).scalar_one_or_none()
            if product is not None:
                # Upgrade products seeded by an earlier version; keep anything edited since.
                if not product.specifications:
                    product.specifications = specs
                elif any(key not in product.specifications for key in specs):
                    # add attributes introduced later; keep values edited since
                    product.specifications = {**specs, **product.specifications}
                if not product.description:
                    product.description = about
                if install is not None and not product.installation_required:
                    product.installation_required = True
                    product.installation_charge = Decimal(install)
                if product.low_stock_threshold == 0:
                    product.low_stock_threshold = threshold
                if product.maintenance_interval_months is None and sku in MAINTENANCE:
                    interval, task = MAINTENANCE[sku]
                    product.maintenance_interval_months = interval
                    product.maintenance_task = task
                continue
            product = Product(
                organization_id=org.id,
                category_id=categories[category_slug].id,
                sku=sku,
                name=name,
                slug=sku.lower(),
                description=about,
                specifications=specs,
                current_price=Decimal(price),
                tax_rate=Decimal(tax),
                warranty_months=warranty,
                installation_required=install is not None,
                installation_charge=Decimal(install or "0"),
                installation_notes=(
                    "Needs a site survey: roof access, shade-free area and DISCOM approval."
                    if category_slug == "solar" and install is not None
                    else None
                ),
                low_stock_threshold=threshold,
                maintenance_interval_months=MAINTENANCE[sku][0] if sku in MAINTENANCE else None,
                maintenance_task=MAINTENANCE[sku][1] if sku in MAINTENANCE else None,
                is_stocked=stock is not None,
                is_published=True,
            )
            session.add(product)
            await session.flush()
            session.add(
                ProductPrice(
                    product_id=product.id, price=product.current_price, tax_rate=product.tax_rate
                )
            )
            if stock is None:
                continue
            session.add(
                StockLevel(
                    organization_id=org.id,
                    product_id=product.id,
                    location_id=warehouse.id,
                    on_hand=stock,
                )
            )
            session.add(
                StockMovement(
                    organization_id=org.id,
                    product_id=product.id,
                    location_id=warehouse.id,
                    movement_type="receipt",
                    quantity=stock,
                    on_hand_after=stock,
                    reserved_after=0,
                    reason="Opening stock (seed)",
                )
            )

        # Demo leads (only into an organisation that has none yet).
        has_leads = (
            await session.execute(
                select(func.count()).select_from(Lead).where(Lead.organization_id == org.id)
            )
        ).scalar_one()
        sales_user = (
            await session.execute(
                select(User).where(
                    User.organization_id == org.id, User.email == "sales@voltline.test"
                )
            )
        ).scalar_one_or_none()
        if not has_leads and sales_user is not None:
            now = utcnow()
            for (
                name,
                phone,
                city,
                category_slug,
                source,
                status,
                value,
                age,
                follow,
                contact,
                owner,
                complete,
            ) in DEMO_LEADS:
                customer = (
                    await session.execute(
                        select(Customer).where(
                            Customer.organization_id == org.id, Customer.phone == phone
                        )
                    )
                ).scalar_one_or_none()
                if customer is None:
                    customer = Customer(organization_id=org.id, full_name=name, phone=phone)
                    session.add(customer)
                    await session.flush()
                created = now - timedelta(days=age)
                last_contact = now - timedelta(days=contact) if contact is not None else None
                lead = Lead(
                    organization_id=org.id,
                    lead_number=await next_document_number(session, org.id, "lead"),
                    customer_id=customer.id,
                    category_id=categories[category_slug].id,
                    source=source,
                    status=status,
                    lost_reason="Chose a cheaper competitor" if status == "lost" else None,
                    assigned_to=sales_user.id if owner == "sales" else None,
                    estimated_value=Decimal(value),
                    next_follow_up_at=None if follow is None else now + timedelta(days=follow),
                    closed_at=now - timedelta(days=5) if status == "lost" else None,
                    city=city,
                    requirements_complete=complete,
                    created_by=sales_user.id,
                    last_activity_at=last_contact or created,
                    last_contact_at=last_contact,
                    created_at=created,
                )
                session.add(lead)
                await session.flush()
                session.add(
                    LeadActivity(
                        lead_id=lead.id,
                        type="created",
                        summary="Lead created (demo data)",
                        occurred_at=created,
                        created_by=sales_user.id,
                    )
                )
                if last_contact is not None:
                    session.add(
                        LeadActivity(
                            lead_id=lead.id,
                            type="call",
                            summary="Discussed requirements and budget",
                            occurred_at=last_contact,
                            created_by=sales_user.id,
                        )
                    )


if __name__ == "__main__":
    asyncio.run(seed())
