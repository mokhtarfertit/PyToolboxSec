import os
import queue
import threading
import urllib.request
import urllib.error

#configuration

THREADS = 10
TARGET = "http://www.blackhatpython.com"
DIRECTORY = "/Users/mimo/Downloads/joomla-3.1.1"

FILTERS = [".jpg",".gif",".png",".css"]

#threads-safe queue
web_paths = queue.Queue()

def collect_files():
    """Collect local file paths and add them to the queue."""

    for r, d, f in os.walk(DIRECTORY):
        for f in files:

            remote_path = os.path.join(root, filename)

            #convert local path to relative URL path
            remote_path = os.path.relpath(remote_path, DIRECTORY)
            remote_path = "/" + remote_path.replace(os.sep, "/")

            #Exclude unwanted extensions
            extension = os.path.splitext(f)[1].lower()