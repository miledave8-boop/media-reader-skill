import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from lib.adapters.douyin import JS_COMMENTS, JS_DETAIL
from lib.adapters.kuaishou import JS_KS_DETAIL
from lib.adapters.xiaohongshu import JS_XHS_DETAIL
from lib.browser import detect_gate, json_unwrap


FIXTURES = Path(__file__).with_name("fixtures")
NODE = shutil.which("node")

# Run the production browser scripts with synthetic page state and API responses.
RUN_SCRIPT = r"""
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { source, fixture } = JSON.parse(readFileSync(0, 'utf8'));

const context = {
  window: fixture.window ?? {},
  document: {
    title: fixture.title ?? '',
    body: { innerText: fixture.pageText ?? '' },
    querySelectorAll: () => []
  },
  location: { pathname: fixture.pathname ?? '/' },
  fetch: async (url) => {
    const response = fixture.responses?.[url];
    if (response === undefined) throw new Error(`Unexpected request: ${url}`);
    return { json: async () => response };
  }
};

async function main() {
  const result = await runInNewContext(source, context, { timeout: 2000 });
  process.stdout.write(JSON.stringify(result));
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
"""


@unittest.skipUnless(NODE, "Node.js is required for offline browser adapter tests")
class TestBrowserAdapters(unittest.TestCase):
    def evaluate(self, source, fixture):
        process = subprocess.run(
            [NODE, "--eval", RUN_SCRIPT],
            input=json.dumps({"source": source, "fixture": fixture}),
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        return json_unwrap(process.stdout)

    def test_douyin_carousel_live_clip_and_comments(self):
        fixture = json.loads((FIXTURES / "douyin.json").read_text(encoding="utf-8"))
        detail = self.evaluate(JS_DETAIL, fixture)
        self.assertTrue(detail["ok"], detail)
        self.assertEqual(detail["content_type"], "live_photo")
        self.assertEqual(detail["image_count"], 2)
        self.assertEqual(detail["live_count"], 1)
        self.assertEqual(detail["images"], [
            "https://media.example.invalid/image01.webp",
            "https://media.example.invalid/image02.webp",
        ])
        still, live = detail["images_detail"]
        self.assertFalse(still["is_live"])
        self.assertTrue(live["is_live"])
        self.assertEqual(live["urls"], ["https://media.example.invalid/image02.webp"])
        self.assertEqual(live["video_urls"], [
            "https://media.example.invalid/live02.mp4",
            "https://media.example.invalid/live02-backup.mp4",
        ])

        comments = self.evaluate(JS_COMMENTS, fixture)
        self.assertTrue(comments["ok"], comments)
        pinned, reply = comments["comments"]
        self.assertEqual(pinned["text"], "Demo pinned comment")
        self.assertTrue(pinned["is_pinned"])
        self.assertTrue(pinned["is_author"])
        self.assertFalse(reply["is_author"])
        self.assertEqual(reply["digg_count"], 2)

    def test_xiaohongshu_selects_requested_note_and_all_media(self):
        fixture = json.loads((FIXTURES / "xiaohongshu.json").read_text(encoding="utf-8"))
        detail = self.evaluate(JS_XHS_DETAIL, fixture)
        self.assertTrue(detail["ok"], detail)
        self.assertEqual(detail["note_id"], "111111111111111111111111")
        self.assertEqual(detail["content_type"], "live_photo")
        self.assertEqual(detail["image_count"], 2)
        self.assertEqual(detail["live_count"], 1)
        still, live = detail["images_detail"]
        self.assertEqual(still["urls"], ["https://media.example.invalid/image01.webp"])
        self.assertEqual(live["urls"], ["https://media.example.invalid/image02.webp"])
        self.assertEqual(live["video_urls"], [
            "https://media.example.invalid/live02.mp4",
            "https://media.example.invalid/live02-backup.mp4",
        ])
        self.assertEqual(detail["comments"][0]["digg_count"], 3)

    def test_xiaohongshu_reports_a_login_wall_without_page_data(self):
        detail = self.evaluate(JS_XHS_DETAIL, {"pageText": "请先登录"})
        self.assertFalse(detail["ok"], detail)
        self.assertEqual(detect_gate(detail["page_text"]), "login_wall:请先登录")

    def test_kuaishou_browser_fallback_reads_all_atlas_images(self):
        fixture = json.loads((FIXTURES / "kuaishou.json").read_text(encoding="utf-8"))
        detail = self.evaluate(JS_KS_DETAIL, fixture)
        self.assertTrue(detail["ok"], detail)
        self.assertEqual(detail["id"], "demo-photo")
        self.assertEqual(detail["content_type"], "images")
        self.assertEqual(detail["images"], [
            "https://media.example.invalid/image01.webp",
            "https://media.example.invalid/image02.webp",
            "https://media.example.invalid/image03.webp",
        ])


if __name__ == "__main__":
    unittest.main()
