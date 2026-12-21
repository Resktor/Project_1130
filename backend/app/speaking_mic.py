"""One half-duplex microphone turn. No file, independent device URL or recording cache."""
from contextlib import ExitStack
import http.client
import time
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from . import usb_robot, wifi_robot, wukong_transport

FORMAT = "pcm16le-16000-mono"
LIMIT = 35 * 32000


class MicResponse(StreamingResponse):
    # StreamingResponse may cancel the consumer between chunks. Always close
    # the underlying connection, even if the browser never reads a first chunk.
    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.resources.close()


def microphone(current):
    with ExitStack() as resources:
        if not wukong_transport.device_lock.acquire(False):
            raise HTTPException(409, "悟空忙，暂未收音")
        resources.callback(wukong_transport.device_lock.release)
        if not current():
            raise HTTPException(409, "已不在学生话轮")
        try:
            port = usb_robot.selected()
            if port:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
                resources.callback(conn.close)
                conn.request("GET", "/audio-stream")
            else:
                conn, headers = resources.enter_context(wifi_robot.paired_connection("/lesson-mic",4))
                conn.request("POST", "/lesson-mic", b"", headers)
            response = conn.getresponse()
            resources.callback(response.close)
            if response.status != 200 or response.getheader("Content-Type") != "application/octet-stream" or (
                    not port and response.getheader("X-Audio-Format") != FORMAT):
                raise HTTPException(503, "请检查悟空麦克风权限和无线桥接版本")
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            raise HTTPException(503, "悟空麦克风未连接") from None

        def chunks():
            remaining = LIMIT
            end = time.monotonic()+35
            check = 0
            try:
                while remaining and time.monotonic()<end:
                    if time.monotonic() >= check:
                        if not current():
                            break
                        check = time.monotonic()+.4
                    data = response.read(min(3200,remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data
            except (OSError, ValueError, http.client.HTTPException, HTTPException):
                return

        result = MicResponse(chunks(), media_type="application/octet-stream", headers={
            "Cache-Control":"no-store", "X-Audio-Format":FORMAT,
            "X-Microphone":"wukong-usb" if port else "wukong-wifi",
        })
        result.resources = resources.pop_all()
        return result
