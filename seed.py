"""Standalone idempotent database seeding script for RuralConnect."""
import os
from app import create_app
from app.services.seeding import seed_all

if __name__ == "__main__":
    app = create_app(os.environ.get("FLASK_ENV", "development"))
    with app.app_context():
        summary = seed_all()
        print("RuralConnect database seeded:", summary)
