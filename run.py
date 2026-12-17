"""Start the GIKI Marketplace server.

    python run.py                 # serve on http://127.0.0.1:5000
    python run.py --port 8080     # another port
    python run.py --host 0.0.0.0  # reachable from other devices on the network
    python run.py --reset-db      # wipe the database + uploads and re-seed demo data
    python run.py --dev           # Flask debug server with auto-reload
"""
import argparse
import os
import shutil

from backend import create_app, init_db, jobs


def main():
    parser = argparse.ArgumentParser(description="GIKI Marketplace server")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")))
    parser.add_argument("--reset-db", action="store_true", help="delete all data and re-seed the demo data")
    parser.add_argument("--dev", action="store_true", help="use the Flask debug server (auto-reload)")
    args = parser.parse_args()

    app = create_app(init_database=False)
    if args.reset_db:
        upload_dir = app.config["UPLOAD_DIR"]
        if os.path.isdir(upload_dir):
            shutil.rmtree(upload_dir)
        os.makedirs(upload_dir, exist_ok=True)
    init_db(app, reset=args.reset_db)

    print(f"GIKI Marketplace running on http://{args.host}:{args.port}")
    print(f"Database: {app.config['DB_PATH']}")
    if not app.config["SMTP_HOST"]:
        print("Email: not set up (GIKI_SMTP_HOST), so emails are written to this log instead of being sent")
    if not args.dev or os.environ.get("WERKZEUG_RUN_MAIN") == "true":  # with --dev, only in the reloaded process
        jobs.start(app)
    if args.dev:
        app.run(host=args.host, port=args.port, debug=True)
        return
    try:
        from waitress import serve
    except ImportError:
        app.run(host=args.host, port=args.port, threaded=True)
    else:
        serve(app, host=args.host, port=args.port, threads=8)


if __name__ == "__main__":
    main()
