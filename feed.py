import requests
import json
import os
from datetime import datetime, UTC
from lxml import etree
from pathlib import Path
from tabulate import tabulate

# Load configuration
def load_config():
    """Load configuration from config.json"""
    with open("config.json", "r") as f:
        return json.load(f)

CONFIG = load_config()

FEED_URL = CONFIG.get("feed_url", "https://status.openai.com/feed.atom")
STATE_FILE = CONFIG.get("state_file", "feed_state.json")
DATA_FILE = CONFIG.get("data_file", "feed_data.json")
UPDATES_FILE = CONFIG.get("updates_file", "feed_updates.json")
REQUEST_TIMEOUT = CONFIG.get("request_timeout", 10)
TABLE_TITLE_MAX_LENGTH = CONFIG.get("table_title_max_length", 50)
TABLE_UPDATED_MAX_LENGTH = CONFIG.get("table_updated_max_length", 19)
TABLE_SUMMARY_MAX_LENGTH = CONFIG.get("table_summary_max_length", 40)


def load_state():
    """Load the last saved state (updated timestamp)"""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return {"updated": None}


def save_state(updated):
    """Save the current state"""
    state = {
        "updated": updated,
        "last_check": datetime.now(UTC).isoformat()
    }
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def load_data():
    """Load previously saved feed data"""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return {"data": [], "updated": None}


def save_data(data):
    """Save feed data to JSON file"""
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def save_updates(updates_data):
    """Save updates to JSON file"""
    with open(UPDATES_FILE, "w") as f:
        json.dump(updates_data, f, indent=2)


def detect_changes(new_entries, old_entries):
    """
    Compare new entries with old entries to detect new and updated ones.
    Returns (new_entries_list, updated_entries_list)
    """
    new_entries_list = []
    updated_entries_list = []
    
    # Create a map of old entries by ID for quick lookup
    old_entries_map = {entry["id"]: entry for entry in old_entries}
    
    for new_entry in new_entries:
        entry_id = new_entry["id"]
        
        if entry_id not in old_entries_map:
            # This is a new entry
            new_entries_list.append(new_entry)
        else:
            # Entry exists, check if updated timestamp changed
            old_entry = old_entries_map[entry_id]
            if new_entry.get("updated") != old_entry.get("updated"):
                # Entry has been updated
                updated_entries_list.append(new_entry)
    
    return new_entries_list, updated_entries_list


def extract_feed_updated(feed_xml):
    """Extract the <updated> timestamp from feed-level metadata"""
    try:
        root = etree.fromstring(feed_xml.encode("utf-8"))
        # Define namespace for Atom
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        updated_elem = root.find("atom:updated", ns)
        if updated_elem is not None and updated_elem.text:
            return updated_elem.text
    except Exception as e:
        print(f"Error parsing XML: {e}")
    return None


def extract_affected_products(summary_html):
    """Extract affected products from the HTML summary"""
    if not summary_html:
        return "N/A"
    
    try:
        # Parse the HTML to find all <li> elements within the affected components section
        from lxml import html
        tree = html.fromstring(summary_html)
        
        # Find all list items
        list_items = tree.xpath("//li/text()")
        
        if list_items:
            # Extract product names (remove status in parentheses if present)
            products = []
            for item in list_items:
                # Remove status like "(Operational)" or "(Degraded)" etc.
                product_name = item.split("(")[0].strip() if item else ""
                if product_name:
                    products.append(product_name)
            
            return ", ".join(products) if products else "N/A"
    except Exception as e:
        pass
    
    return "N/A"


def extract_entries(feed_xml):
    """Extract all entries from the feed"""
    entries = []
    try:
        root = etree.fromstring(feed_xml.encode("utf-8"))
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        
        for entry in root.findall("atom:entry", ns):
            entry_data = {}
            
            title_elem = entry.find("atom:title", ns)
            entry_data["title"] = title_elem.text if title_elem is not None else None
            
            id_elem = entry.find("atom:id", ns)
            entry_data["id"] = id_elem.text if id_elem is not None else None
            
            updated_elem = entry.find("atom:updated", ns)
            entry_data["updated"] = updated_elem.text if updated_elem is not None else None
            
            summary_elem = entry.find("atom:summary", ns)
            entry_data["summary"] = summary_elem.text if summary_elem is not None else None
            
            # Extract affected products from summary
            entry_data["affected_products"] = extract_affected_products(entry_data["summary"])
            
            link_elem = entry.find("atom:link", ns)
            entry_data["link"] = link_elem.get("href") if link_elem is not None else None
            
            entries.append(entry_data)
    except Exception as e:
        print(f"Error extracting entries: {e}")
    
    return entries


def poll_feed():
    """Poll the OpenAI status feed and update JSON if changed"""
    state = load_state()
    current_data = load_data()
    
    try:
        resp = requests.get(FEED_URL, timeout=REQUEST_TIMEOUT)
        
        if resp.status_code != 200:
            # print(f"[{datetime.now(UTC).isoformat()}] Error: Status code {resp.status_code}")
            return
        
        # Extract feed updated timestamp from XML body
        feed_updated = extract_feed_updated(resp.text)
        
        if feed_updated is None:
            # print(f"[{datetime.now(UTC).isoformat()}] Could not extract updated timestamp")
            return
        
        # Check if updated timestamp has changed
        if feed_updated == state["updated"]:
            # print(f"[{datetime.now(UTC).isoformat()}] Feed timestamp unchanged: {feed_updated}")
            return
        
        # Feed has been updated
        # print(f"[{datetime.now(UTC).isoformat()}] Feed updated! New timestamp: {feed_updated}")
        
        # Extract entries
        entries = extract_entries(resp.text)
        
        # Update data with all current entries (always update if feed timestamp changed)
        new_data = {
            "data": entries,
            "updated": feed_updated,
            "last_saved": datetime.now(UTC).isoformat()
        }
        save_data(new_data)
        save_state(feed_updated)
        # print(f"✓ Saved {len(entries)} entries to {DATA_FILE}")
        
        # Detect new and updated entries
        old_entries = current_data.get("data", [])
        new_entries_list, updated_entries_list = detect_changes(entries, old_entries)
        
        # Only update feed_updates.json if there are new or updated entries
        if len(new_entries_list) == 0 and len(updated_entries_list) == 0:
            # print(f"[{datetime.now(UTC).isoformat()}] No new or updated entries detected")
            return
        
        # Combine new and updated entries for the updates file
        all_changes = new_entries_list + updated_entries_list
        
        # Create updates report
        updates_data = {
            "feed_updated": feed_updated,
            "last_saved": datetime.now(UTC).isoformat(),
            "total_entries": len(all_changes),
            "new_entries_count": len(new_entries_list),
            "updated_entries_count": len(updated_entries_list),
            "data": all_changes
        }
        
        # Save the updates file
        save_updates(updates_data)
        
        # Print table of new and updated entries
        table_data = []
        for entry in all_changes:
            table_data.append([
                entry.get("title", "N/A")[:TABLE_TITLE_MAX_LENGTH],
                entry.get("updated", "N/A")[:TABLE_UPDATED_MAX_LENGTH],
                entry.get("affected_products", "N/A")[:TABLE_SUMMARY_MAX_LENGTH],
                entry.get("summary", "N/A")[:TABLE_SUMMARY_MAX_LENGTH] if entry.get("summary") else "N/A"
            ])
        
        print(f"\n[{datetime.now(UTC).isoformat()}] New/Updated Entries:")
        print(tabulate(table_data, headers=["Title", "Updated", "Affected Products", "Summary"], tablefmt="grid"))
        print(f"✓ new_entries_count: {len(new_entries_list)}, updated_entries_count: {len(updated_entries_list)}\n")
        
    except requests.RequestException as e:
        # print(f"[{datetime.utcnow().isoformat()}] Request error: {e}")
        pass
    except Exception as e:
        # print(f"[{datetime.utcnow().isoformat()}] Unexpected error: {e}")
        pass