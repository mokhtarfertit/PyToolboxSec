import os
import queue
import threading
import urllib.request
import urllib.error

#configuration

THREADS = 10
TARGET = "http://127.0.0.1:8000"
DIRECTORY = "/home/mimo/Desktop/python3_lab/joomla"

FILTERS = [".jpg",".gif",".png",".css"]

#threads-safe queue
web_paths = queue.Queue()

def collect_files():
    """Collect local file paths and add them to the queue."""

    for root, directories, files in os.walk(DIRECTORY):
        for filename in files:

            remote_path = os.path.join(root, filename)

            #convert local path to relative URL path
            remote_path = os.path.relpath(remote_path, DIRECTORY)
            remote_path = "/" + remote_path.replace(os.sep, "/")

            #Exclude unwanted extensions
            extension = os.path.splitext(filename)[1].lower()

            if extension not in FILTERS:
                web_paths.put(remote_path)


def test_remote():
    """Test queued paths against the authorized target."""

    while True:
        try:
            path = web_paths.get_nowait()
        except queue.Empty:
            break

        url = TARGET.rstrip("/") + path

        request = urllib.request.Request(url)

        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                print(f"[{response.status}] => {path}")

        except urllib.error.HTTPError as error:
            print(f"[{error.code}] => {path}")

        except urllib.error.URLError as error:
            print(f"[ERROR] {path}: {error.reason}")

        finally:
            web_paths.task_done()


def main():
    collect_files()

    print(f"Files queued: {web_paths.qsize()}")

    threads = []

    for i in range(THREADS):
        print(f"Spawning thread: {i}")

        thread = threading.Thread(target=test_remote)
        thread.start()

        threads.append(thread)

    # Wait for all threads to finish
    for thread in threads:
        thread.join()

    print("Scanning completed.")


if __name__ == "__main__":
    main()