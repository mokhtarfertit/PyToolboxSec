import urllib.request
import urllib.parse
import urllib.error
import threading
import queue


threads = 50
target_url = "http://testphp.vulnweb.com"
wordlist_file = "/tmp/all.txt" # from SVNDigger
resume = None
user_agent = "Mozilla/5.0 (X11; Linux x86_64; rv:19.0) Gecko/20100101Firefox/19.0"


def build_wordlist(wordlist_file):
    # Read the wordlist
    with open(wordlist_file, "rb") as fd:
        raw_words = fd.readlines()

    found_resume = False
    words = queue.Queue()

    for word in raw_words:

        word = word.rstrip().decode("utf-8", errors="replace")

        if resume is not None:

            if found_resume:
                words.put(word)

            else:
                if word == resume:
                    found_resume = True
                    print(f"Resuming wordlist from: {resume}")

        else:
            words.put(word)

    return words

def dir_bruter(word_queue, extensions=None):

    while True:
        try:
            attempt = word_queue.get_nowait()
        except queue.Empty:
            break

        attempt_list = []

        # Check whether the word has a file extension
        if "." not in attempt:
            attempt_list.append("/%s/" % attempt)
        else:
            attempt_list.append("/%s" % attempt)

        # Add extensions if provided
        if extensions:
            for extension in extensions:
                attempt_list.append("/%s%s" % (attempt, extension))

        # Iterate over candidate paths
        for brute in attempt_list:

            url = "%s%s" % (
                target_url,
                urllib.parse.quote(brute)
            )

            try:
                headers = {}
                headers["User-Agent"] = user_agent

                request = urllib.request.Request(
                    url,
                    headers=headers
                )

                with urllib.request.urlopen(request, timeout=5) as response:

                    if len(response.read()):
                        print("[%d] => %s" % (response.status, url))

            except urllib.error.HTTPError as error:

                if error.code != 404:
                    print("!!! %d => %s" % (error.code, url))

            except urllib.error.URLError as error:
                print("[ERROR] => %s" % error.reason)

            finally:
                word_queue.task_done()
