
import os
import zlib
import cv2
import numpy as np

from collections import defaultdict
from scapy.all import rdpcap, TCP


# Directories
pictures_directory = "/home/mimo/pic_carver/pictures"
faces_directory = "/home/mimo/pic_carver/faces"

pcap_file = "bhp.pcap"


# Load OpenCV face detector
face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)


# Create directories if they don't exist
os.makedirs(pictures_directory, exist_ok=True)
os.makedirs(faces_directory, exist_ok=True)


# Reassemble TCP streams
def reassemble_tcp(packets):

    flows = defaultdict(list)

    for packet in packets:

        if TCP not in packet:
            continue

        tcp = packet[TCP]
        payload = bytes(tcp.payload)

        if not payload:
            continue

        # HTTP server responses (port 80)
        if tcp.sport == 80:

            key = (
                packet[0][1].src,
                packet[0][1].dst,
                tcp.sport,
                tcp.dport
            )

            flows[key].append((tcp.seq, payload))

    streams = []

    for key, segments in flows.items():

        segments.sort(key=lambda x: x[0])

        stream = bytearray()
        next_seq = None

        for seq, payload in segments:

            if next_seq is None:
                stream.extend(payload)
                next_seq = seq + len(payload)

            elif seq >= next_seq:
                stream.extend(payload)
                next_seq = seq + len(payload)

            else:
                # Ignore retransmitted/overlapping bytes
                overlap = next_seq - seq

                if overlap < len(payload):
                    stream.extend(payload[overlap:])
                    next_seq += len(payload) - overlap

        streams.append(bytes(stream))

    return streams


# Extract HTTP headers
def get_http_headers(header_data):

    headers = {}

    lines = header_data.decode(
        "iso-8859-1", errors="replace"
    ).split("\r\n")

    for line in lines[1:]:

        if ":" in line:

            key, value = line.split(":", 1)

            headers[key.strip().lower()] = value.strip()

    return headers


# Decode HTTP chunked transfer encoding
def decode_chunked(data):

    result = bytearray()
    position = 0

    while True:

        end = data.find(b"\r\n", position)

        if end == -1:
            return None, None

        size_line = data[position:end].split(b";")[0].strip()

        try:
            size = int(size_line, 16)
        except ValueError:
            return None, None

        position = end + 2

        if size == 0:

            trailer_end = data.find(b"\r\n\r\n", position)

            if trailer_end != -1:
                return bytes(result), trailer_end + 4

            if data[position:position + 2] == b"\r\n":
                return bytes(result), position + 2

            return None, None

        if position + size + 2 > len(data):
            return None, None

        result.extend(data[position:position + size])

        position += size + 2

    return bytes(result), position


# Extract image data from HTTP response
def extract_image(headers, body):

    content_type = headers.get("content-type", "").lower()

    image_type = None

    if "image/jpeg" in content_type:
        image_type = "jpg"

    elif "image/png" in content_type:
        image_type = "png"

    elif "image/gif" in content_type:
        image_type = "gif"

    elif "image/webp" in content_type:
        image_type = "webp"

    # Detect image format using file signatures
    if body.startswith(b"\xff\xd8\xff"):
        image_type = "jpg"

    elif body.startswith(b"\x89PNG\r\n\x1a\n"):
        image_type = "png"

    elif body.startswith((b"GIF87a", b"GIF89a")):
        image_type = "gif"

    elif body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        image_type = "webp"

    if image_type is None:
        return None, None

    return body, image_type


# Face detection
def face_detect(image_data, file_name):

    image = cv2.imdecode(
        np.frombuffer(image_data, dtype=np.uint8),
        cv2.IMREAD_COLOR
    )

    if image is None:
        return False

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    faces = face_cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(30, 30)
    )

    # Save detected face crops
    for index, (x, y, w, h) in enumerate(faces):

        face = image[y:y+h, x:x+w]

        face_name = f"{file_name}_face_{index}.jpg"

        cv2.imwrite(
            os.path.join(faces_directory, face_name),
            face
        )

    return len(faces) > 0


# Parse HTTP responses
def parse_http_responses(stream):

    position = 0

    while position < len(stream):

        start = stream.find(b"HTTP/", position)

        if start == -1:
            break

        header_end = stream.find(b"\r\n\r\n", start)

        if header_end == -1:
            break

        header_block = stream[start:header_end]

        headers = get_http_headers(header_block)

        status_line = header_block.split(b"\r\n", 1)[0]

        # Skip informational responses
        try:
            status = int(status_line.split()[1])
        except (ValueError, IndexError):
            position = header_end + 4
            continue

        body_start = header_end + 4

        if 100 <= status < 200 or status in (204, 304):
            position = body_start
            continue

        remaining = stream[body_start:]

        transfer_encoding = headers.get(
            "transfer-encoding", ""
        ).lower()

        if "chunked" in transfer_encoding:

            body, consumed = decode_chunked(remaining)

            if body is None:
                break

            position = body_start + consumed

        elif "content-length" in headers:

            try:
                length = int(headers["content-length"])
            except ValueError:
                break

            if len(remaining) < length:
                break

            body = remaining[:length]

            position = body_start + length

        else:
            # Close-delimited HTTP response
            body = remaining
            position = len(stream)

        # Handle compressed HTTP responses
        encoding = headers.get("content-encoding", "").lower()

        try:
            if encoding == "gzip":
                body = zlib.decompress(body, 16 + zlib.MAX_WBITS)

            elif encoding == "deflate":
                try:
                    body = zlib.decompress(body)
                except zlib.error:
                    body = zlib.decompress(
                        body, -zlib.MAX_WBITS
                    )

        except zlib.error:
            continue

        yield headers, body


# Main image carver
def http_assembler(pcap_file):

    carved_images = 0
    faces_detected = 0

    print("[*] Reading PCAP:", pcap_file)

    packets = rdpcap(pcap_file)

    print("[*] Reassembling TCP streams...")

    streams = reassemble_tcp(packets)

    for stream in streams:

        for headers, body in parse_http_responses(stream):

            image, image_type = extract_image(headers, body)

            if image is None:
                continue

            file_name = (
                f"pic_carver_{carved_images}.{image_type}"
            )

            image_path = os.path.join(
                pictures_directory, file_name
            )

            with open(image_path, "wb") as fd:
                fd.write(image)

            carved_images += 1

            print("[+] Extracted:", file_name)

            try:

                result = face_detect(image, file_name)

                if result:
                    faces_detected += 1
                    print("[+] Face detected:", file_name)

            except Exception as error:
                print("[!] Face detection error:", error)

    return carved_images, faces_detected


# Execute
if __name__ == "__main__":

    carved_images, faces_detected = http_assembler(pcap_file)

    print("\n========== RESULTS ==========")

    print("Extracted:", carved_images, "images")

    print("Detected:", faces_detected, "images containing faces")

    print("Pictures directory:", pictures_directory)

    print("Faces directory:", faces_directory)
