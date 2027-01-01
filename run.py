"""Start the Northwind Labs HRMS portal.

    python run.py            # start the server (creates and seeds the DB on first run)
    python run.py --reset    # delete the local DB and seed again from data/seed/
"""
import os
import sys

from hrms import create_app
from hrms.db import reset_database

if __name__ == "__main__":
    app = create_app()
    if "--reset" in sys.argv:
        reset_database(app)
        print("Database reset and seeded again.")
    port = int(os.environ.get("PORT", "5000"))
    print(f"Northwind HRMS running on http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
