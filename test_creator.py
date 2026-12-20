import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from creator import invoke, serve


class Workflow(unittest.TestCase):
    def test_brief(self):
        plan = invoke("brief", dict(goal="Balance a shelf", viewer="Renter",
                                    steps=["Measure", "Fit", "Test"], seconds=101,
                                    samples=["I tried it. It worked!", "We did it."]))
        self.assertEqual([x["start"] for x in plan["scenes"]], [0, 33, 67])
        self.assertEqual(plan["scenes"][-1]["end"], 101)
        self.assertEqual(plan["voice"]["median_sentence_words"], 3)
        self.assertEqual(len(plan["openings"]), 3)
        self.assertIn("Balance a shelf", plan["thumbnail"])
        self.assertEqual(plan["scenes"][1]["words"], 79)

    def test_edit(self):
        result = invoke("edit", {"script": "Try it. Try it. " + "word " * 30 + "end."})
        self.assertEqual(result["repeat_lines"], [2])
        self.assertEqual(result["long_lines"], [3])
        self.assertEqual(result["words"], 35)
        self.assertEqual(result["seconds"], 15)

    def test_metadata(self):
        data = dict(titles=["Șină", "A"*101], description="Learn", seconds=30,
                    chapters=[dict(at=i, label=str(i)) for i in [0, 10, 20]])
        result = invoke("package", data)
        self.assertEqual(result["description"], "Learn\n\n00:00 0\n00:10 10\n00:20 20")
        self.assertEqual(result["titles"][0]["length"], 4)
        self.assertFalse(result["titles"][1]["valid"])
        self.assertTrue(invoke("package", dict(titles=["a"*100], description="b"*5000,
                                               seconds=1))["titles"][0]["valid"])
        for bad in [dict(seconds=29), dict(description="x"*4999), dict(titles=["a>"]),
                    dict(chapters=data["chapters"][:2]), dict(chapters=data["chapters"][::-1]),
                    dict(chapters=[dict(at=i, label="A") for i in [0, 9, 20]])]:
            with self.subTest(bad=list(bad)), self.assertRaises(ValueError):
                invoke("package", data | bad)

    def test_evidence(self):
        videos = [dict(channel="a", title=str(x), views=x) for x in [20, 5, 10]]
        videos += [dict(channel="b", title="B", views=1000)]
        result = invoke("ideas", dict(videos=videos))
        self.assertEqual(result["leaders"][0]["ratio"], 2)
        self.assertEqual(result["leaders"][0]["title"], "20")
        self.assertEqual(result["excluded"], ["b"])
        points = [dict(at=i, percent=p) for i, p in [(0, 111), (5, 97), (50, 80)]]
        report = invoke("retention", dict(points=points, sections=[
            dict(at=0, label="Build"), dict(at=10, label="Test")]))
        self.assertEqual(report["drop"], dict(start=5, end=50, points=17,
                                               sections=["Build", "Test"]))
        points[2]["percent"] = 120
        self.assertIsNone(invoke("retention", dict(points=points[1:]))["drop"])
        with self.assertRaises(ValueError):
            invoke("retention", dict(points=points[::-1]))

    def test_schedule_and_replies(self):
        row = dict(views=0, minutes=0, subscribers=5)
        result = invoke("week", dict(current=row | {"views": 10, "minutes": 25}, previous=row,
                                     topics=["Cut"], slots=[dict(time="2027-01-03T11:00+02:00", audience=1),
                                                           dict(time="2027-01-02T09:00+02:00", audience=15)]))
        self.assertEqual(result["calendar"][0]["time"], "2027-01-02T09:00+02:00")
        self.assertIsNone(result["changes"]["views"]["percent"])
        self.assertEqual(result["average_minutes"], 2.5)
        result = invoke("replies", dict(comments=["Why?", "More, please!", "Why?"]))
        self.assertEqual([r["id"] for r in result["queue"]], [1, 2, 3])
        self.assertEqual(result["queue"][0]["kind"], "question")
        self.assertFalse(result["published"])

    def test_invalid(self):
        for name, args in [("brief", dict(goal=" ", viewer="a", steps=["a"], seconds=100)),
                           ("edit", dict(script="x", wpm=True)), ("edit", dict(script="x", word=2)),
                           ("ideas", dict(videos=[])), ("edit", None), ("replies", dict(comments=[""])),
                           ("week", dict(current={}, previous={})), ("unknown", {})]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                invoke(name, args)

    def test_cli_examples(self):
        for tool in ("brief", "package", "retention", "edit", "week", "replies", "ideas"):
            example = Path("examples", tool + ".json").read_bytes()
            p = subprocess.run([sys.executable, "-B", "creator.py", tool], input=example,
                               capture_output=True, check=True)
            self.assertTrue(json.loads(p.stdout))

    def test_stdio(self):
        import io
        def rpc(method, ident=None, **params):
            data = dict(jsonrpc="2.0", method=method, params=params)
            if ident is not None:
                data["id"] = ident
            return json.dumps(data).encode()
        frames = [b"{", rpc("tools/list", 0), rpc("initialize", 1, protocolVersion="2025-06-18",
                  clientInfo={"name":"Ada","version":"dev"}, capabilities={}),
                  rpc("notifications/initialized"), rpc("tools/list", 2),
                  rpc("tools/call", 3, name="shorts", arguments={}),
                  rpc("tools/call", 4, name="edit", arguments={"script": ""}),
                  rpc("tools/call", "ok", name="edit", arguments={"script": "Test me."})]
        output = io.BytesIO()
        serve(io.BytesIO(b"\n".join(frames)), output, None)
        rows = [json.loads(x) for x in output.getvalue().splitlines()]
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]["error"]["code"], -32700)
        self.assertIn("error", rows[1])
        self.assertEqual(rows[2]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(rows[3]["result"]["tools"]), 7)
        self.assertIn("error", rows[4])
        self.assertTrue(rows[5]["result"]["isError"])
        self.assertEqual(rows[6]["id"], "ok")
        self.assertEqual(json.loads(rows[6]["result"]["content"][0]["text"])["words"], 2)


FF = os.environ.get("CREATOR_FFMPEG") or shutil.which("ffmpeg")


class Render(unittest.TestCase):
    def setUp(self):
        self.assertTrue(FF, "media tests require FFmpeg")

    def test_render(self):
        with tempfile.TemporaryDirectory(prefix="edit space ") as temp:
            root = Path(temp)
            video = root / "input.mp4"
            def ff(*args):
                return subprocess.check_output([FF, "-v", "error", *args], timeout=60)
            ff("-f", "lavfi", "-i", "color=black:s=320x240:r=24:d=3",
               "-f", "lavfi", "-i", "sine=duration=3", "-c:v", "libx264", str(video))
            original = video.read_bytes()
            def dimensions(path):
                header = ff("-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "ppm", "-")
                return header.splitlines()[1]

            def pixels(path, at):
                raw = ff("-i", str(path), "-ss", str(at), "-frames:v", "1",
                         "-pix_fmt", "gray", "-f", "rawvideo", "-")
                return len(raw), max(raw)
            thumbs = dict(video=video.name, frames=[dict(at=1, text="Here")])
            for _ in range(2):
                out = invoke("thumbnails", thumbs, root)
                image = root / out["files"][0]
                self.assertEqual(dimensions(image), b"1280 720")
                self.assertEqual(pixels(image, 0)[0], 1280*720)
                self.assertGreater(pixels(image, 0)[1], 150)
            self.assertEqual(len(list(root.glob("*/*.jpg"))), 2)
            clip = dict(start=1, end=2.5)
            data = dict(video=video.name, clips=[clip],
                        captions=[dict(start=0.8, end=1.6, text="Proof")])
            short = root / invoke("shorts", data, root)["files"][0]
            self.assertEqual(dimensions(short), b"1080 1920")
            count, peak = pixels(short, 0.2)
            self.assertEqual(count, 1080*1920)
            self.assertGreater(peak, 150)
            self.assertLess(pixels(short, 1)[1], 40)
            self.assertGreater(len(ff("-i", str(short), "-map", "0:a", "-f", "s16le", "-")), 0)
            for name in ("../input.mp4", "missing.mp4", str(video), "a:stream.mp4"):
                with self.assertRaises(ValueError):
                    invoke("thumbnails", thumbs | dict(video=name), root)
            for bad in [dict(start=1, end=1), dict(start=2, end=9)]:
                with self.assertRaises(ValueError):
                    invoke("shorts", data | dict(clips=[bad]), root)
            with self.assertRaises(ValueError):
                invoke("thumbnails", thumbs | dict(frames=[dict(at=12, text="Late")]), root)
            (root / "sub.srt").write_text("1\n00:00:00,500 --> 00:00:02,100\nTest\n")
            sub = dict(video=video.name, clips=[clip], srt="sub.srt")
            result = root / invoke("shorts", sub, root)["files"][0]
            self.assertGreater(pixels(result, 0.3)[1], 150)
            before = set(root.iterdir())
            for tool, invalid in [("shorts", data | sub), ("shorts", sub | dict(clips=[clip, dict(start=2, end=7)])),
                                  ("shorts", data | dict(captions=data["captions"]*2))]:
                with self.assertRaises(ValueError):
                    invoke(tool, invalid, root)
            self.assertEqual(set(root.iterdir()), before)
            self.assertEqual(video.read_bytes(), original)
            ff("-i", str(video), "-an", "-c:v", "copy", str(root / "silent.mp4"))
            shots = invoke("thumbnails", thumbs | dict(frames=thumbs["frames"]*2), root)
            self.assertEqual(len(set(shots["files"])), 2)
            args = dict(video="silent.mp4", clips=[dict(start=1.3, end=2.3), dict(start=2, end=3)],
                        captions=[dict(start=1.3, end=1.31, text="Here"),
                                  dict(start=1.395, end=1.405, text="Edge"), dict(start=1.9, end=3.1, text="End")])
            outputs = invoke("shorts", args, root)["files"]
            self.assertEqual(len(set(outputs)), 2)
            self.assertGreater(pixels(root / outputs[0], 0)[1], 150)
            self.assertGreater(pixels(root / outputs[0], 0.1)[1], 150)
            self.assertGreater(pixels(root / outputs[1], 0.8)[1], 150)
            before = set(root.iterdir())
            for invalid in [dict(clips=[dict(start=2, end=3.04)]), dict(clips=[dict(start=0, end=0.999)]),
                            dict(clips=[dict(start=0, end=1)], captions=[dict(start=0.01, end=0.02, text="Lost")])]:
                with self.assertRaises(ValueError):
                    invoke("shorts", args | invalid, root)
            self.assertEqual(set(root.iterdir()), before)

    def test_replaced_outputs(self):
        from unittest.mock import patch
        for swap in ("directory", "file"):
            with self.subTest(swap=swap), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                subprocess.run([FF,"-v","error","-f","lavfi","-i","color=s=128x72:d=1",
                                str(root/"input.mp4")], check=True, timeout=60)
                original = Path.open

                def opening(path, *args, **kwargs):
                    if path.name == ("cover-1.jpg" if swap == "directory" else "cover-2.jpg"):
                        first = path.parent / "cover-1.jpg"
                        if swap == "directory":
                            path.parent.rename(root/"moved")
                            path.parent.mkdir()
                            first = path.parent / "marker"
                        else:
                            first.rename(root/"moved")
                        first.write_text("foreign")
                    return original(path, *args, **kwargs)

                with patch.object(Path, "open", opening), self.assertRaises(ValueError):
                    invoke("thumbnails", dict(video="input.mp4", frames=[dict(at=0,text="Hi")]*2), root)
                name = "marker" if swap == "directory" else "cover-1.jpg"
                self.assertEqual(next(root.glob("creator-*/" + name)).read_text(), "foreign")


class Imports(unittest.TestCase):
    def test_srt(self):
        from media import read_cues
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "notes.srt"
            file.write_text("1\n00:00:01,234 --> 00:00:04,000\nMy\ncaption\n", encoding="utf-8-sig")
            self.assertEqual(read_cues(root, file.name), [dict(start=1.234, end=4, text="My caption")])
            file.write_text("1\n00:00:00,000 --> 00:00:01,000\na\n2\n00:00:01,000 --> 00:00:02,000\nb")
            with self.assertRaises(ValueError):
                read_cues(root, file.name)
            file.write_text("1\n00:00:00,000 --> 00:00:01,000\nInput --> Output\n")
            self.assertEqual(read_cues(root, file.name)[0]["text"], "Input --> Output")
            file.write_text("1\n00:00:00,000 --> 00:00:01,000\n00:00:01,000 --> next step\n")
            self.assertEqual(read_cues(root, file.name)[0]["text"], "00:00:01,000 --> next step")
            file.write_text("bad", encoding="utf-8")
            for name in (file.name, "../notes.srt", "notes.txt"):
                with self.assertRaises(ValueError):
                    read_cues(root, name)

    def test_online(self):
        from youtube import Client
        from unittest.mock import patch
        from io import BytesIO
        fake = Client("test-only")
        with patch("youtube.HTTPSConnection") as constructor:
            conn = constructor.return_value
            def respond(data, status=200):
                response = BytesIO(json.dumps(data).encode())
                response.status = status
                conn.getresponse.return_value = response
            respond({"rows": [[33, 72, 8, 2]]})
            self.assertEqual(fake.report("2026-10-10", "2026-10-16")["subscribers"], 6)
            respond({"rows": [[0.1, 1.12], [0.2, 0.9]]})
            self.assertEqual(fake.curve("2026-10-10", "2026-10-16", "abcdefghijk", 90)[0],
                             {"at": 9, "percent": 112})
            respond({"items": [{"snippet":{"topLevelComment":{"id":"root", "snippet":{"textDisplay":"Why?"}},
                                         "totalReplyCount":0}}]})
            self.assertEqual(fake.comments("abcdefghijk")["comments"][0]["id"], "root")
            respond({"id":"published"})
            self.assertEqual(fake.reply("root","It is removable."), {"id":"published"})
            self.assertEqual(conn.request.call_args.args[0], "POST")
            self.assertEqual(json.loads(conn.request.call_args.kwargs["body"])["snippet"]["parentId"], "root")
            respond({"secret":"test-only"}, 403)
            with self.assertRaisesRegex(ValueError, "403") as exc:
                fake.comments("abcdefghijk")
            self.assertNotIn("test-only", str(exc.exception))
            self.assertEqual(conn.request.call_count, 5)
            for args in [("bad", "2026-01-01"), ("2026-02-01","2026-01-01")]:
                with self.assertRaises(ValueError):
                    fake.report(*args)
            with self.assertRaises(ValueError):
                fake.comments("invalid;filter")
            self.assertEqual(conn.request.call_count, 5)

    def test_publication_gate(self):
        import youtube
        from unittest.mock import patch
        from creator import catalog
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "fake")
            path.write_text("test-only", encoding="ascii")
            client = youtube.Client.load(path)
            self.assertEqual({row["name"] for row in catalog(client)}, {"report", "comments", "curve"})
            with self.assertRaises(ValueError):
                invoke("reply", {}, client)
            with patch("youtube.HTTPSConnection") as ctor, patch("sys.stdin.isatty", return_value=False):
                with self.assertRaises(ValueError):
                    youtube.publish(path, "parent")
                ctor.assert_not_called()
            with patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), \
                    patch("youtube.HTTPSConnection") as ctor, patch("builtins.print"):
                with patch("builtins.input", side_effect=["Hello", "no"]):
                    self.assertTrue(youtube.publish(path, "parent")["cancelled"])
                ctor.assert_not_called()
                reply = ctor.return_value.getresponse.return_value
                reply.status = 200
                reply.read.return_value = b'{"id":"sent"}'
                with patch("builtins.input", side_effect=["Hello", "POST"]):
                    self.assertEqual(youtube.publish(path, "parent")["id"], "sent")
                self.assertEqual(ctor.return_value.request.call_count, 1)
            path.write_text("not a token", encoding="ascii")
            with self.assertRaises(ValueError):
                youtube.Client.load(path)

    def test_frames(self):
        import io
        from creator import LIMIT
        out = io.BytesIO()
        serve(io.BytesIO(b'x'*(LIMIT+5)+b'\n{"id":1,"id":2}\n'
                         b'{"jsonrpc":"2.0","id":4,"method":"ping"}\n'), out, None)
        rows = [json.loads(row) for row in out.getvalue().splitlines()]
        self.assertEqual([r["error"]["code"] for r in rows[:2]], [-32700, -32700])
        self.assertEqual(rows[2]["result"], {})

    def test_bad_schedule(self):
        stats = dict(views=12, minutes=8, subscribers=1)
        for times in [["2026-03-01T10:00"], ["2026-03-01T10:00Z", "2026-03-01T11:00+01:00"]]:
            with self.assertRaises(ValueError):
                invoke("week", dict(current=stats, previous=stats, topics=["A"],
                                    slots=[dict(time=t, audience=1) for t in times]))

    def test_malformed_responses(self):
        from unittest.mock import patch
        import youtube
        client = youtube.Client("test-only")
        with patch("youtube.HTTPSConnection") as constructor:
            conn = constructor.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"rows":[[1,2,3,4]]}' + b" "*(1024*1024)
            with self.assertRaisesRegex(ValueError, "exceeds 1 MiB"):
                client.report("2026-01-01","2026-01-02")
            for body in [b"{}", b"bad", b'{"rows":[["12","60",8,2]]}']:
                response.read.return_value = body
                with self.assertRaises(ValueError):
                    client.report("2026-01-01","2026-01-02")
            response.read.return_value = b'{"rows":[[0.4,true]]}'
            with self.assertRaises(ValueError):
                client.curve("2026-01-01","2026-01-02","abcdefghijk",60)
            response.read.return_value = b'{"id":null}'
            with self.assertRaisesRegex(ValueError, "before retrying"):
                client.reply("root","Okay")
            response.read.return_value = b'{"items":[],"nextPageToken":"next"}'
            self.assertEqual(client.comments("abcdefghijk","page2")["next_page"], "next")
            self.assertIn("pageToken=page2",conn.request.call_args.args[1])
            response.read.side_effect = TimeoutError()
            with self.assertRaises(ValueError):
                client.comments("abcdefghijk")

    def test_invalid_handshake(self):
        import io
        init = dict(protocolVersion="2025-06-18", capabilities={}, clientInfo={"name":"test", "version":"1"})
        records = [dict(method="initialize", id=1), dict(method="initialize", id=2, params=init),
                   dict(method="notifications/initialized", params=[]), dict(method="tools/list", id=3),
                   dict(method="notifications/initialized"), dict(method="tools/list", id=4)]
        frames = [json.dumps({"jsonrpc":"2.0", **r}).encode() for r in records]
        out = io.BytesIO()
        serve(io.BytesIO(b"\n".join(frames)), out, None)
        rows = [json.loads(row) for row in out.getvalue().splitlines()]
        self.assertIn("error", rows[0])
        self.assertIn("result", rows[1])
        self.assertIn("error", rows[2])
        self.assertIn("tools", rows[3]["result"])
