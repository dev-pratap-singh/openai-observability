from apscheduler.schedulers.blocking import BlockingScheduler
from feed import poll_feed
import signal
import sys
from datetime import datetime, UTC
import json

# Load configuration
def load_config():
    """Load configuration from config.json"""
    with open("config.json", "r") as f:
        return json.load(f)

CONFIG = load_config()
POLLING_INTERVAL_SECONDS = CONFIG.get("polling_interval_seconds", 30)


def main():
    """Start the cron job scheduler"""
    print(f"Starting OpenAI Status Feed Poller at {datetime.now(UTC).isoformat()}")
    print(f"Polling every {POLLING_INTERVAL_SECONDS} seconds...")
    print("Press Ctrl+C to stop\n")
    
    scheduler = BlockingScheduler()
    
    # Schedule the poll_feed job to run at configured interval
    scheduler.add_job(
        poll_feed,
        "interval",
        seconds=POLLING_INTERVAL_SECONDS,
        id="poll_feed_job",
        name="Poll OpenAI Status Feed",
        replace_existing=True
    )
    
    # Run the first poll immediately
    poll_feed()
    
    try:
        scheduler.start()
    except KeyboardInterrupt:
        print("\n\nShutting down scheduler...")
        scheduler.shutdown()
        print("Stopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
