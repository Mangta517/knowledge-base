import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_indexes as indexes
import lint_kb as lint
import sync_github as sync

SHA = "a" * 40
NEW_SHA = "b" * 40
REVIEW = (
    "<!-- HUMAN-NOTES:START -->\n"
    "## 个人复盘与后续思考\n\n"
    "（由人工补充与维护）\n"
    "<!-- HUMAN-NOTES:END -->"
)


class TemporaryWorkspace(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(lint, "ROOT", self.root))
        self.enterContext(patch.object(indexes, "ROOT", self.root))
        self.enterContext(patch.object(sync, "ROOT", self.root))
        self.enterContext(patch.object(sync, "REGISTRY", self.root / "registry.yaml"))

    def write(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class LintTests(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.project = lint.Note(Path("wiki/projects/demo.md"), {
            "title": "示例", "description": "固件示例", "type": "project", "id": "demo", "tags": [],
            "created": date(2026, 11, 21), "updated": "2026-11-24", "draft": False,
            "repo": "owner/demo", "repo_url": "https://github.com/owner/demo",
            "visibility": "public", "publish_policy": "public", "tier": "core", "status": "maintained",
            "domains": ["embedded"], "tech_stack": ["STM32", "CAN", "Keil"],
            "primary_language": "C", "stars": 0, "synced_commit": SHA, "featured": True,
            "related_topics": [], "related_adrs": [],
        }, REVIEW)
        self.repos = {"demo": {
            **{key: self.project.meta[key] for key in lint.REGISTRY_FIELDS},
            "available": True, "snapshot_commit": SHA,
        }}

    def snapshot(self, commit=SHA):
        self.write("raw/snapshots/demo/meta.json", json.dumps({"commit": commit}))
        self.write("raw/snapshots/demo/readme.md", "README")
        self.write("raw/snapshots/demo/tree.txt", "src\nsrc/main file.c\nsrc/name(x).c\nMakefile\n")

    def source_anchor(self):
        self.snapshot()
        self.project.body = "## 接口 · USART1\n\n" + REVIEW
        raw = b"/* header */\r\n\tint service(void)\r\n\t{\r\n\t\treturn 1;  \r\n\t}\r\n"
        path = "src/main file.c"
        source = self.write(f"raw/snapshots/demo/sources/{path}", "")
        source.write_bytes(raw)
        self.write("raw/snapshots/demo/meta.json", json.dumps({
            "commit": SHA, "source_blobs": {path: lint.git_blob_sha(raw)},
        }))
        return {
            "id": "demo-service", "project_id": "demo", "path": path, "symbol": "service",
            "start_line": 2, "end_line": 5, "highlight_lines": [2, 4], "title": "串口服务",
            "category": "外设驱动", "summary": "处理串口输入。", "engineering_details": ["按行读取。"],
            "related_docs": [{"id": "demo", "section": "接口 · USART1", "section_slug": "接口--usart1"}],
        }

    def test_source_anchor_rejects_invalid_declarations_and_cache(self):
        spec = self.source_anchor()
        draft = lint.Note(Path("wiki/topics/draft.md"), {"draft": True}, "")
        notes = {"demo": self.project, "draft": draft}
        _, trees = lint.check_registry(notes, self.repos)
        for change, reason in (
            ({"id": "demo"}, "唯一"),
            ({"path": "Makefile"}, ".c 或 .h"),
            ({"path": "src/not-listed.c"}, "目录树"),
            ({"path": "../main.c"}, "目录树"),
            ({"path": "src/name(x).c"}, "缺少源码缓存"),
            ({"end_line": 6}, "超出源码行号范围"),
            ({"start_line": True}, "超出源码行号范围"),
            ({"highlight_lines": [2, 6]}, "highlight_lines"),
            ({"highlight_lines": [4, 2, 2]}, "highlight_lines"),
            ({"symbol": "serv"}, "symbol"),
            ({"category": "未知"}, "category"),
            ({"related_docs": [{"id": "draft"}]}, "未发布"),
            ({"related_docs": [{"id": "demo", "section_slug": "不存在"}]}, "未命中 H2/H3"),
        ):
            with self.subTest(change=change):
                self.write(lint.SOURCE_ANCHORS_PATH, json.dumps([{**spec, **change}]))
                anchors, errors = lint.load_source_anchors(notes, self.repos, trees)
                self.assertEqual(anchors, [])
                self.assertIn(reason, errors[0])
        self.write(lint.SOURCE_ANCHORS_PATH, json.dumps([spec]))
        with patch.dict(self.repos["demo"], {"snapshot_commit": NEW_SHA}):
            self.assertIn("snapshot_commit", lint.load_source_anchors(notes, self.repos, trees)[1][0])
        self.write("raw/snapshots/demo/sources/src/main file.c", "int service(void);")
        self.assertIn("blob 校验值不一致", lint.load_source_anchors(notes, self.repos, trees)[1][0])

    def test_source_anchor_rejects_extra_cached_file(self):
        spec = self.source_anchor()
        extra = "raw/snapshots/demo/sources/extra/unused.c"
        self.write(extra, "int unused;")
        self.write(lint.SOURCE_ANCHORS_PATH, json.dumps([spec]))
        notes = {"demo": self.project}
        _, trees = lint.check_registry(notes, self.repos)
        _, errors = lint.load_source_anchors(notes, self.repos, trees)
        self.assertEqual(errors, [f"{extra}: 源码缓存文件未列入精讲清单"])

    def test_source_blobs_without_cached_files_are_rejected(self):
        self.snapshot()
        self.write("raw/snapshots/demo/meta.json", json.dumps({
            "commit": SHA, "source_blobs": {"src/main file.c": NEW_SHA},
        }))
        _, errors = lint.load_source_anchors({"demo": self.project}, self.repos, {})
        self.assertEqual(errors, [
            "raw/snapshots/demo/meta.json: source_blobs 条目未列入精讲清单 (src/main file.c)",
        ])

    def test_build_indexes_slices_offline_and_reuses_output_bytes(self):
        spec = self.source_anchor()
        self.project.meta["created"] = self.project.meta["created"].isoformat()
        self.write(lint.SOURCE_ANCHORS_PATH, json.dumps([spec]))
        self.write("registry.yaml", json.dumps({"owner": "owner", "repos": self.repos}))
        with (patch.object(indexes, "load_notes", return_value=({"demo": self.project}, [])),
              patch.object(sys, "argv", ["build_indexes.py"]), contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(indexes.main(), 0)
            before = {path: (self.root / path).read_bytes() for path in indexes.JSON_PATHS}
            self.assertEqual(indexes.main(), 0)
        self.assertEqual({path: (self.root / path).read_bytes() for path in before}, before)
        catalog, _, stats = (json.loads(raw) for raw in before.values())
        anchor, = catalog["source_anchors"]
        self.assertEqual(anchor["code"], "\tint service(void)\n\t{\n\t\treturn 1;  \n\t}")
        self.assertEqual(anchor["url"], f"https://github.com/owner/demo/blob/{SHA}/src/main%20file.c#L2-L5")
        self.assertEqual(anchor["highlight_lines"], [2, 4])
        self.assertEqual(stats["counts"]["total_source_anchors"], 1)
        self.assertEqual(stats["counts"]["total_source_lines"], 4)
        self.assertEqual(stats["by_anchor_category"], {"外设驱动": 1})

    def test_evidence_stats_deduplicate_files_across_equivalent_urls(self):
        base = f"https://github.com/owner/demo/blob/{SHA}"
        self.project.body = f"{base}/main.c#L1\n{base}/main%2Ec#L9\n{base}/other.c\n{base}/config.ioc\n"
        catalog, _, stats = indexes.build_data({"demo": self.project}, "owner")
        self.assertEqual(catalog["projects"][0]["evidence_count"], 3)
        self.assertEqual(stats["counts"]["unique_evidence_files"], 2)
        self.assertEqual(stats["by_evidence_repo"], {"owner/demo": {"project_id": "demo", "count": 3, "unique_files": 2}})

    def test_frontmatter_fields_and_human_notes(self):
        malformed = self.write("wiki/projects/invalid.md", "---\n- list\n---\n")
        with self.assertRaisesRegex(ValueError, "YAML 映射"):
            lint.read_note(malformed)
        self.assertEqual(list(lint.check_fields(self.project)), [])
        self.project.meta["draft"] = "false"
        self.project.meta["updated"] = "2026-11-20"
        self.project.body = REVIEW.replace("HUMAN-NOTES:END", "OTHER:END")
        errors = "\n".join(lint.check_fields(self.project))
        for issue in ("draft 必须为布尔值", "updated 早于 created", "HUMAN-NOTES"):
            self.assertIn(issue, errors)

    def test_optional_visual_fields_validate_shape_and_length(self):
        self.project.meta.update(
            mcu="STM32F103C8",
            signal_flow=["接收", "解析", "发布"],
            highlights=[{"label": "接口", "value": "CAN"}, {"label": "内核", "value": "Cortex-M3"}],
        )
        self.assertEqual(list(lint.check_fields(self.project)), [])
        self.project.meta.update(mcu=None, signal_flow=["接收", "解析"], highlights=[{"label": "接口"}, None])
        errors = list(lint.check_fields(self.project))
        self.assertEqual([error.split()[0] for error in errors], ["mcu", "signal_flow", "highlights"])

    def test_signal_flow_step_length_limit(self):
        self.project.meta["signal_flow"] = ["接收", "字" * 16, "发布"]
        self.assertEqual(list(lint.check_fields(self.project)), [])
        self.project.meta["signal_flow"][1] += "字"
        self.assertEqual(list(lint.check_fields(self.project)), ["signal_flow 第 2 步超过 16 字符"])

    def test_reading_tracks_reject_unpublished_and_invalid_steps(self):
        draft = lint.Note(Path("wiki/topics/embedded/draft.md"), {"draft": True}, "")
        notes = {"demo": self.project, "draft": draft}
        self.assertEqual(lint.load_reading_tracks(notes), ([], []))
        self.write(lint.READING_TRACKS_PATH, """
- id: demo
  title: 示例路线
  summary: 示例介绍
  steps:
    - { id: demo, role: 入门, focus: 启动入口 }
    - { id: draft, role: 专题, focus: 草稿 }
    - { id: missing, role: 排障, focus: 失效节点 }
    - { id: demo, role: 专题, focus: "" }
""")
        _, errors = lint.load_reading_tracks(notes)
        self.assertEqual(len(errors), 3)
        self.assertIn("未发布或不存在 (draft)", errors[0])
        self.assertIn("未发布或不存在 (missing)", errors[1])
        self.assertIn("非空单行 id、role 和 focus", errors[2])

    def test_backdrop_presets_validate_fields_and_exactly_one_default(self):
        self.assertEqual(lint.load_backdrop_presets(), ([], []))
        blueprint = {"id": "blueprint", "label": "蓝图晨光", "summary": "工程坐标格", "default": True}
        vellum = {"id": "vellum", "label": "暖纸手记", "summary": "细纸纹"}
        presets = [blueprint, vellum, {**vellum, "id": "aurora", "default": False}]
        self.write(lint.BACKDROP_PRESETS_PATH, json.dumps(presets))
        self.assertEqual(lint.load_backdrop_presets(), (presets, []))

        cases = (
            (blueprint, "必须是数组"),
            ([blueprint, {**vellum, "id": "blueprint"}], "id 重复"),
            ([blueprint, {**vellum, "id": "unknown"}], "id 枚举值非法"),
            ([vellum], "恰好有一项 default: true"),
            ([blueprint, {**vellum, "default": True}], "恰好有一项 default: true"),
            ([blueprint, {**vellum, "default": "true"}], "default 必须为布尔值"),
            ([blueprint, {**vellum, "default": 1}], "default 必须为布尔值"),
            ([blueprint, {**vellum, "label": " "}], "label 必须是非空单行字符串"),
            ([blueprint, {**vellum, "summary": "第一行\n第二行"}], "summary 必须是非空单行字符串"),
            ([blueprint, {**vellum, "extra": True}], "必须含 id、label、summary"),
            ([blueprint, {"id": "vellum", "label": "暖纸手记"}], "必须含 id、label、summary"),
        )
        for data, message in cases:
            with self.subTest(data=data):
                self.write(lint.BACKDROP_PRESETS_PATH, json.dumps(data))
                _, errors = lint.load_backdrop_presets()
                self.assertEqual(len(errors), 1)
                self.assertIn(message, errors[0])

    def test_page_backdrop_overrides_validate_and_export_independently(self):
        for value in (None, "", "unknown", ["atlas"]):
            with self.subTest(value=value):
                self.project.meta.update(backdrop_motif=value, backdrop_tone=value)
                self.assertEqual(list(lint.check_fields(self.project)), [
                    "backdrop_motif 枚举值非法", "backdrop_tone 枚举值非法",
                ])

        for overrides, expected in (
            ({"backdrop_motif": "atlas"}, {"motif": "atlas", "tone": "amber"}),
            ({"backdrop_tone": "violet"}, {"motif": "bus", "tone": "violet"}),
            ({"backdrop_motif": "atlas", "backdrop_tone": "violet"}, {"motif": "atlas", "tone": "violet"}),
        ):
            with self.subTest(overrides=overrides):
                self.project.meta.pop("backdrop_motif", None)
                self.project.meta.pop("backdrop_tone", None)
                self.project.meta.update(overrides)
                self.assertEqual(list(lint.check_fields(self.project)), [])
                catalog, _, stats = indexes.build_data({"demo": self.project}, "owner")
                item = catalog["projects"][0]
                self.assertEqual(item["backdrop"], expected)
                self.assertTrue(overrides.keys().isdisjoint(item))
                self.assertEqual(stats["by_backdrop_motif"], {expected["motif"]: 1})

    def test_backdrop_config_is_read_by_both_entry_points_and_generation_is_reproducible(self):
        self.snapshot()
        self.project.meta["backdrop_tone"] = "rose"
        self.write(self.project.path, f"---\n{lint.yaml.safe_dump(self.project.meta)}---\n{REVIEW}\n")
        self.write("registry.yaml", json.dumps({"owner": "owner", "repos": self.repos}))
        paths = [self.root / path for path in (*indexes.JSON_PATHS, "index.md", "llms.txt", "llms-full.txt")]
        presets = [{"id": "blueprint", "label": "蓝图晨光", "summary": "工程坐标格", "default": True}]

        with patch.object(sys, "argv", ["build_indexes.py"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(indexes.main(), 0)
            self.assertNotIn("backdrop_presets", json.loads(paths[0].read_bytes()))
            self.write(lint.BACKDROP_PRESETS_PATH, json.dumps(presets))
            self.assertEqual(indexes.main(), 0)
            generated = [path.read_bytes() for path in paths]
            catalog = json.loads(generated[0])
            self.assertEqual(catalog["backdrop_presets"], presets)
            self.assertEqual(catalog["projects"][0]["backdrop"], {"motif": "bus", "tone": "rose"})
            self.assertEqual(indexes.main(), 0)
            self.assertEqual([path.read_bytes() for path in paths], generated)

            self.write(lint.BACKDROP_PRESETS_PATH, "[]")
            with contextlib.redirect_stderr(io.StringIO()) as diagnostics:
                self.assertEqual(indexes.main(), 1)
            self.assertIn(lint.BACKDROP_PRESETS_PATH, diagnostics.getvalue())
            self.assertEqual([path.read_bytes() for path in paths], generated)
        with contextlib.redirect_stdout(io.StringIO()) as diagnostics:
            self.assertEqual(lint.main(), 1)
        self.assertIn(lint.BACKDROP_PRESETS_PATH, diagnostics.getvalue())

    def test_wikilink_format_and_bidirectional_relations(self):
        topic = lint.Note(Path("wiki/topics/embedded/bus.md"), {
            "type": "topic", "draft": False, "related_projects": [],
        }, "[[demo|档案]]")
        adr = lint.Note(Path("wiki/adr/ADR-0001-bus.md"), {
            "type": "adr", "draft": False, "related_projects": ["demo"],
        }, "")
        notes = {"demo": self.project, "bus": topic, adr.path.stem: adr}
        self.project.body = "[[bus]] [[missing|无效]] `[[hidden|样例]]`"
        self.project.meta["related_topics"] = ["bus"]
        errors, _ = lint.check_links(notes)
        self.assertEqual(len(errors), 4)
        self.assertTrue(any("[[id|显示文本]]" in error for error in errors))
        self.assertTrue(any("引用目标不存在或类型不符 missing" in error for error in errors))
        self.assertTrue(any("related_projects 缺少反向关联 demo" in error for error in errors))
        self.assertTrue(any("related_adrs 缺少反向关联 ADR-0001-bus" in error for error in errors))
        self.project.body = "[[bus|专题]]"
        topic.meta["related_projects"] = ["demo"]
        self.project.meta["related_adrs"] = [adr.path.stem]
        self.assertEqual(lint.check_links(notes), ([], []))

    def test_registry_matches_snapshot_and_public_project(self):
        self.snapshot()
        notes = {"demo": self.project}
        self.assertEqual(lint.check_content(notes, {"repos": self.repos}), ([], []))
        self.project.meta["stars"] = 1
        self.snapshot(NEW_SHA)
        (self.root / "raw/snapshots/demo/readme.md").unlink()
        errors, _ = lint.check_registry(notes, self.repos)
        self.assertEqual(len(errors), 3)
        self.assertTrue(any("stars" in error for error in errors))
        self.assertTrue(any("commit 与 snapshot_commit" in error for error in errors))
        self.assertTrue(any("readme.md" in error for error in errors))
        errors, _ = lint.check_registry({}, self.repos)
        self.assertTrue(any("缺少对应的公开项目档案" in error for error in errors))
        errors, _ = lint.check_registry(notes, {})
        self.assertTrue(any("项目未登记" in error for error in errors))

    def test_source_removed_from_public_inventory_blocks_publication(self):
        self.snapshot()
        self.repos["demo"]["available"] = False
        notes = {"demo": self.project}
        registry = {"owner": "owner", "repos": self.repos}
        errors, warnings = lint.check_content(notes, registry)
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 2)
        self.assertIn(str(self.project.path), errors[0])
        self.assertIn(str(Path("raw/snapshots/demo")), errors[1])
        with (patch.object(lint, "load_notes", return_value=(notes, [])),
              patch.object(lint, "load_yaml", return_value=registry),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(lint.main(), 1)
        with (patch.object(indexes, "load_notes", return_value=(notes, [])),
              patch.object(indexes, "load_yaml", return_value=registry),
              patch.object(sys, "argv", ["build_indexes.py"]),
              contextlib.redirect_stderr(io.StringIO())):
            self.assertEqual(indexes.main(), 1)
        self.assertFalse((self.root / "data/catalog.json").exists())

    def test_published_project_requires_snapshot_commit_and_files(self):
        notes = {"demo": self.project}
        self.repos["demo"]["snapshot_commit"] = None
        errors, _ = lint.check_content(notes, {"repos": self.repos})
        self.assertEqual(errors, [f"{self.project.path}: 公开档案的 snapshot_commit 必须是 40 位 Git SHA"])
        self.repos["demo"]["snapshot_commit"] = SHA
        errors, _ = lint.check_content(notes, {"repos": self.repos})
        self.assertEqual(len(errors), len(lint.SNAPSHOT_FILES))
        self.assertTrue(all("缺少快照文件" in error for error in errors))

    def test_embedded_asset_resolves_nested_path_for_catalog(self):
        self.write("wiki/assets/boards/front-panel.svg", "<svg/>")
        notes = {"demo": self.project}
        self.project.body = "![[front-panel.svg|面板]] ![[../assets/boards/front-panel.svg]]"
        self.assertEqual(lint.check_links(notes), ([], []))
        catalog, _, _ = indexes.build_data(notes, "owner")
        self.assertEqual(catalog["projects"][0]["assets"], {
            "front-panel.svg": "boards/front-panel.svg",
            "../assets/boards/front-panel.svg": "boards/front-panel.svg",
        })
        self.write("wiki/assets/other/front-panel.svg", "<svg/>")
        errors, _ = lint.check_links(notes)
        self.assertEqual(len(errors), 1)
        self.assertIn("图片名称不唯一", errors[0])
        self.project.body = "![[assets/boards/front-panel.svg]]"
        self.assertEqual(lint.check_links(notes), ([], []))

    def test_catalog_ignores_examples_in_markdown_code_blocks(self):
        self.write("wiki/assets/panel.svg", "<svg/>")
        self.project.body = (
            "    ![[example-only.svg]]\n\n"
            ">     ![[quoted-example.svg]]\n\n"
            "> ```markdown\n> ![[quoted-fence.svg]]\n> ```\n\n"
            "```text\n![[fenced-example.svg]]\n```\n\n"
            "示例 ``第一行\n![[multiline-example.svg]] `x` ``，以及正文。\n\n"
            "正文\n    ![[panel.svg]]"
        )
        notes = {"demo": self.project}
        self.assertEqual(lint.check_links(notes), ([], []))
        catalog, _, _ = indexes.build_data(notes, "owner")
        self.assertEqual(catalog["projects"][0]["assets"], {"panel.svg": "panel.svg"})

    def test_markdown_images_must_resolve_within_published_assets(self):
        self.write("wiki/assets/boards/board (v2).svg", "<svg/>")
        self.write("wiki/projects/internal.svg", "<svg/>")
        self.project.body = (
            "![面板 [v2]](../assets/boards/board%20(v2).svg#pins)\n\n"
            "![内部][outside]\n\n"
            "[outside]: internal.svg\n\n"
            "![外部](https://example.org/board.svg)\n\n"
            "    ![示例](internal.svg)\n"
        )
        errors, warnings = lint.check_links({"demo": self.project})
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("wiki/assets 下存在的文件 internal.svg", errors[0])

    def test_wikilink_with_square_brackets_reaches_graph(self):
        topic = lint.Note(Path("wiki/topics/embedded/bus.md"), {
            "title": "总线", "description": "总线说明", "type": "topic", "id": "bus", "tags": [],
            "created": "2026-11-24", "updated": "2026-11-24", "draft": False,
            "domain": "embedded", "related_projects": [],
        }, "")
        self.project.body = "[[bus|总线 [v2]]]，示例 `[[missing|版本 [v2]]]`"
        notes = {"demo": self.project, "bus": topic}
        self.assertEqual(lint.check_links(notes), ([], []))
        _, graph, _ = indexes.build_data(notes, "owner")
        self.assertEqual(graph["edges"], [{"source": "demo", "target": "bus", "kind": "wikilink"}])
        self.assertIn(r"[总线 \[v2\]](./topics/embedded/bus/)", indexes.corpus_body(self.project, notes))

    def test_unregistered_snapshot_blocks_lint_and_public_source_check(self):
        self.snapshot()
        errors, warnings = lint.check_content({}, {"repos": {}})
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("快照目录未登记在 registry.yaml", errors[0])
        self.repos["demo"]["snapshot_commit"] = None
        errors, _ = lint.check_registry({}, self.repos)
        self.assertIn("快照目录必须登记有效", errors[0])

        with (patch.object(sync, "load_notes", return_value=({}, [])),
              patch.object(sync, "gh") as gh,
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            self.assertEqual(sync.check_public_sources({"repos": {}}), 1)
            gh.assert_not_called()
        self.assertIn("快照目录未登记", stderr.getvalue())

    def test_source_links_validate_refs_and_tree_paths(self):
        self.snapshot()
        repo = "https://github.com/OWNER/Demo"
        self.project.body = (
            f"[有效]({repo}/blob/{SHA}/src/main%20file.c#L2-L6)\n"
            f"[带空格的引用][src]\n\n[src]: <{repo}/blob/{SHA}/src/main file.c#L2>\n\n"
            f"[带空格的内联目标](<{repo}/blob/{SHA}/src/main file.c#L3>)\n"
            f"<{repo}/blob/{SHA}/src/name(x).c>\n"
            f"[目录]({repo}/tree/{SHA}/src/)\n"
            f"[浮动]({repo}/blob/main/Makefile)\n"
            f"[旧提交]({repo}/blob/{NEW_SHA}/Makefile)\n"
            f"[死链]({repo}/blob/{SHA}/src/MAIN%20file.c)\n"
            f"[空路径]({repo}/blob/{SHA}/)\n"
            f"[文件当作目录]({repo}/tree/{SHA}/Makefile)\n"
            f"[目录当作文件]({repo}/blob/{SHA}/src)\n"
            f"`{repo}/blob/main/ignored`\n"
            f"<!-- {repo}/blob/main/ignored -->\n"
            f"```text\n{repo}/blob/main/ignored\n```\n"
            "[外部](" + repo.replace("Demo", "Other") + "/blob/main/README.md)"
        )
        errors, trees = lint.check_registry({"demo": self.project}, self.repos)
        self.assertEqual(errors, [])
        registered = {"owner/demo": ("demo", SHA)}
        errors = list(lint.check_source_links(self.project, registered, trees))
        self.assertEqual(len(errors), 6)
        self.assertIn("固定 40 位 SHA", errors[0])
        self.assertIn("synced_commit 不一致", errors[1])
        self.assertTrue(all("快照目录树中不存在" in error for error in errors[2:]))
        self.repos["demo"]["snapshot_commit"] = NEW_SHA
        self.snapshot(NEW_SHA)
        errors, trees = lint.check_registry({"demo": self.project}, self.repos)
        self.assertEqual((errors, trees), ([], {}))
        self.assertEqual(len(list(lint.check_source_links(self.project, registered, trees))), 2)

    def test_mermaid_static_checks(self):
        self.project.body = (
            "```mermaid\n\n```\n"
            "~~~mermaid\n%% 暂无\n~~~\n"
            "```mermaid\nunsupported TD\n```\n"
            "```mermaid\nflowchart TD\nA[文本(带括号)] --> B[\"正常(带括号)\"]\n```\n"
            "```mermaid\nflowchart TD\nA[(\"存储(v2)\")] --> B[[\"子流程(v2)\"]]\n```\n"
            "```mermaid\n%% 注释\nstateDiagram-v2\n[*] --> Idle\n```\n"
            "<!--\n```mermaid\nignored\n```\n-->\n"
            "````text\n```mermaid\nignored\n```\n````\n"
        )
        errors = list(lint.check_mermaid(self.project))
        self.assertEqual(len(errors), 4)
        self.assertIn("必须使用双引号", errors[-1])
        self.assertIn("文本(带括号)", errors[-1])

    def test_nonempty_fences_require_a_language(self):
        cases = (
            ("```\nuint8_t count;\n```", True),
            ("~~~   \noutput\n~~~", True),
            ("- 示例\n  ```\n  output\n  ```", True),
            ("> ```\n> output\n> ```", True),
            ("``` {#sample}\noutput\n```", True),
            ("```\noutput", True),
            ("~~~\n  \n~~~", False),
            ("```c++ {1}\nint count;\n```", False),
            ("~~~text\noutput\n~~~", False),
            ("<!--\n```\nexample\n```\n-->", False),
            ("````markdown\n```\nexample\n```\n````", False),
            ("    indented code", False),
        )
        for draft in (True, False):
            self.project.meta["draft"] = draft
            for body, fails in cases:
                with self.subTest(draft=draft, body=body):
                    self.project.body = body
                    errors = list(lint.check_markdown_format(self.project))
                    self.assertEqual(len(errors), int(fails))
                    if fails:
                        self.assertIn("代码块缺少语言标识", errors[0])

    def test_published_callouts_require_a_title_on_the_marker_line(self):
        self.project.body = (
            "> [!NOTE]   \n> 后续正文\n\n"
            "> [!WARNING]+\n> 后续正文\n\n"
            "> [!TIP] <!-- 隐藏注释 -->\n\n"
            "> [!note] 源码事实基线\n\n"
            "> [!TIP]- 调试记录\n\n"
            "> 普通引用\n\n"
            "> ## [!NOTE]\n\n"
            "```markdown\n> [!NOTE]\n```\n\n"
            "> ```text\n> [!NOTE]\n> ```\n\n"
            "<!--\n> [!NOTE]\n-->\n"
        )
        self.snapshot()
        notes = {"demo": self.project}
        registry = {"repos": self.repos}
        errors, warnings = lint.check_content(notes, registry)
        self.assertEqual(warnings, [])
        self.assertEqual(errors, [
            f"{self.project.path}: 正文第 {line} 行 Callout 缺少标题" for line in (1, 4, 7)
        ])
        self.project.meta["draft"] = True
        self.assertEqual(list(lint.check_markdown_format(self.project)), [])

    def test_secret_scan_and_redaction(self):
        self.write("registry.yaml", "owner: owner\nrepos: {}\n")
        token = "ghp_" + "x" * 32
        self.write("actual.txt", "\n" + token)
        for path in ("apps/portal/.astro/cache.json", "apps/portal/public/wiki-assets/image.svg", "pnpm-lock.yaml", "uv.lock"):
            self.write(path, token)
        self.assertEqual(list(lint.secret_hits("\n" + token)), [("GitHub token", 2)])
        self.assertEqual(lint.redact_secrets("错误：" + token), "错误：[已隐藏]")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(lint.main(), 1)
        self.assertIn("actual.txt:2: 疑似凭据 (GitHub token)", output.getvalue())
        self.assertNotIn(token, output.getvalue())
        self.assertNotIn("cache.json", output.getvalue())
        self.assertNotIn("image.svg", output.getvalue())
        self.assertNotIn("lock", output.getvalue())


class TroubleshootingTests(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.note = lint.Note(Path("wiki/troubleshooting/TS-0001-demo.md"), {
            "title": "示例", "description": "排障示例", "type": "troubleshooting", "id": "TS-0001-demo",
            "tags": [], "created": "2026-11-21", "updated": "2026-11-24", "draft": False,
            "ts_id": "TS-0001", "severity": "medium", "related_projects": [],
            "phases": ["接收", "校验", "发布"], "root_cause": "缺少结束标记", "located_by": "抓取接收帧",
        }, REVIEW)

    def test_published_visual_fields_are_required(self):
        for key in ("phases", "root_cause", "located_by"):
            del self.note.meta[key]
        self.assertEqual(list(lint.check_fields(self.note)), [
            "公开排障页缺少字段 phases",
            "公开排障页缺少字段 root_cause",
            "公开排障页缺少字段 located_by",
        ])
        self.note.meta["draft"] = True
        self.assertEqual(list(lint.check_fields(self.note)), [])

    def test_summary_requires_nonempty_single_line_of_at_most_120_chars(self):
        self.assertEqual(list(lint.check_fields(self.note)), [])
        for key in ("root_cause", "located_by"):
            for value in ("", "   ", "第一行\n第二行", "结尾换行\n", ["列表"], 1, None, "字" * 121):
                with self.subTest(key=key, value=value):
                    self.note.meta[key] = value
                    errors = list(lint.check_fields(self.note))
                    self.assertEqual(len(errors), 1)
                    self.assertTrue(errors[0].startswith(f"{key} "))
            self.note.meta[key] = "字" * 120
        self.assertEqual(list(lint.check_fields(self.note)), [])
        self.note.meta["draft"] = True
        self.note.meta["located_by"] = "第一行\n第二行"
        self.assertEqual(list(lint.check_fields(self.note)), ["located_by 必须是非空单行字符串"])

    def test_phases_requires_three_to_five_single_lines(self):
        for value in ("接收", [], ["接收"] * 2, ["接收"] * 6, ["接收", " ", "发布"], ["接收", "校\n验", "发布"]):
            with self.subTest(value=value):
                self.note.meta["phases"] = value
                self.assertEqual(list(lint.check_fields(self.note)), ["phases 必须含 3–5 个非空单行字符串"])
        self.note.meta["phases"] = ["接收", "校验", "暂存", "提交", "发布"]
        self.assertEqual(list(lint.check_fields(self.note)), [])

    def test_phase_step_length_limit(self):
        self.note.meta["phases"] = ["接收", "字" * 16, "发布"]
        self.assertEqual(list(lint.check_fields(self.note)), [])
        self.note.meta["phases"][1] += "字"
        self.assertEqual(list(lint.check_fields(self.note)), ["phases 第 2 步超过 16 字符"])

    def test_core_sections_require_visible_second_level_headings(self):
        self.note.body = (
            "### 错误原因与触发机理\n\n"
            "<pre class=\"source\">\n\n## 错误原因与触发机理\n\n</pre>\n\n"
            "<!--\n## 错误原因与触发机理\n-->\n\n"
            "<!-- 备注 -->## 错误原因与触发机理\n\n"
            "```markdown\n## 定位过程与关键证据\n```\n\n"
            "> ## 具体排查流程\n\n"
            + REVIEW.replace("## 个人复盘与后续思考", "## 具体排查流程")
        )
        notes = {self.note.path.stem: self.note}
        errors, warnings = lint.check_content(notes, {"repos": {}})
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 3)
        for heading in ("错误原因与触发机理", "定位过程与关键证据", "具体排查流程"):
            self.assertIn(f"{self.note.path}: 公开排障页缺少二级标题「{heading}」", errors)
        self.note.meta["draft"] = True
        self.assertEqual(lint.check_content(notes, {"repos": {}}), ([], []))
        self.note.meta["draft"] = False
        self.note.body = "## 错误原因与触发机理\n\n  ## 定位过程与关键证据 ##\n\n## 具体排查流程\n\n" + REVIEW
        self.assertEqual(lint.check_content(notes, {"repos": {}}), ([], []))


class IndexTests(TemporaryWorkspace):
    def test_page_backdrop_matches_portal_fallback(self):
        for project_id, domains, stack, motif, tone in (
            ("Iwip", [], [], "network", "teal"),
            ("bootloader", ["Networking"], ["CAN"], "network", "teal"),
            ("flight", [], ["lwIP", "CAN"], "network", "teal"),
            ("demo", [], ["EthernetRMII"], "network", "teal"),
            ("demo", [], ["仅lwIP模式"], "network", "teal"),
            ("bootloader", [], [], "bus", "amber"),
            ("mspm0g3507", [], ["CAN", "K230"], "bus", "amber"),
            ("demo", [], ["W25Q16"], "bus", "amber"),
            ("flight", [], [], "control", "sky"),
            ("demo", [], ["K230"], "control", "sky"),
            ("demo", [], ["bxCAN", "lwIP2"], "rtos", "mint"),
        ):
            with self.subTest(project_id=project_id, domains=domains, stack=stack):
                meta = {"type": "project", "id": project_id, "domains": domains, "tech_stack": stack}
                self.assertEqual(indexes.resolve_page_backdrop(meta), {"motif": motif, "tone": tone})

        for kind, domain, motif, tone in (
            ("topic", "networking", "network", "teal"),
            ("topic", "embedded", "index", "mint"),
            ("adr", None, "ledger", "amber"),
            ("troubleshooting", None, "probe", "rose"),
            ("synthesis", None, "atlas", "violet"),
        ):
            with self.subTest(kind=kind, domain=domain):
                self.assertEqual(indexes.resolve_page_backdrop({"type": kind, "domain": domain}), {"motif": motif, "tone": tone})

    def test_word_count_removes_markdown_targets_and_keeps_code(self):
        markup = f'''<!-- hidden words -->
[驱动](https://github.com/owner/demo/blob/{SHA}/a(b)c.c "extra title") ![示意](<images/name file.svg>)
```text
int port
```
{REVIEW}
'''
        self.assertEqual(indexes.word_count(markup), indexes.word_count("驱动 示意 text int port"))
        self.assertEqual(indexes.word_count("`[keep](literal text)`"), 3)
        self.assertEqual(indexes.word_count("[`appmain`](https://example.org/file)"), 1)
        self.assertEqual(indexes.table_count("| A | B |\n| :- | -: |\n```text\n| a |\n| --- |\n```"), 1)

    def test_human_notes_and_corpus_links(self):
        self.assertFalse(indexes.has_human_notes(REVIEW))
        self.assertFalse(indexes.has_human_notes(REVIEW.replace("（由人工补充与维护）", "<!-- 提示 -->")))
        actual = REVIEW.replace("（由人工补充与维护）", "板上测得两次重试。")
        self.assertTrue(indexes.has_human_notes(actual))
        adr = lint.Note(Path("wiki/adr/ADR-0001-demo.md"), {}, "")
        project = lint.Note(Path("wiki/projects/demo.md"), {}, actual + "\n[[ADR-0001-demo|详见]]\n`[[ADR-0001-demo|示例]]`")
        body = indexes.corpus_body(project, {"ADR-0001-demo": adr})
        self.assertIn("板上测得两次重试。", body)
        self.assertIn("[详见](./adr/adr-0001-demo/)", body)
        self.assertIn("`[[ADR-0001-demo|示例]]`", body)
        self.assertNotIn("HUMAN-NOTES", body)
        self.assertEqual(indexes.clean_body(REVIEW), "")

    def test_corpus_preserves_code_with_wikilinks_and_comments(self):
        examples = (
            "    [[demo|示例]] <!-- literal -->\n\n"
            ">     [[demo|引用示例]]\n\n"
            "示例 ``第一行\n[[demo|行内示例]] <!-- literal --> `x` ``。\n\n"
            "> ```md\n> [[demo|引用围栏]]\n> ```\n\n"
        )
        project = lint.Note(Path("wiki/projects/demo.md"), {}, examples + "[[demo|档案]]")
        self.assertEqual(indexes.corpus_body(project, {"demo": project}), examples + "[档案](./projects/demo/)")

    def test_corpus_preserves_wiki_embeds_as_published_images(self):
        self.write("wiki/assets/boards/面板 v2.svg", "<svg/>")
        body = (
            "![[面板 v2.svg|引脚 [A]]] ![[../assets/boards/面板 v2.svg]]\n\n"
            "示例 `![[missing.svg]]`"
        )
        note = lint.Note(Path("wiki/projects/demo.md"), {}, body)
        url = "./wiki-assets/boards/%E9%9D%A2%E6%9D%BF%20v2.svg"
        self.assertEqual(indexes.corpus_body(note, {}), (
            rf"![引脚 \[A\]](<{url}>) ![面板 v2.svg](<{url}>)" + "\n\n示例 `![[missing.svg]]`"
        ))

    def test_corpus_rebases_inline_and_reference_attachments_to_site_root(self):
        body = (
            "[`手册`](<../../assets/boards/参考 (v2).pdf?mode=1&amp;lang=zh#pins> \"板卡手册\")\n\n"
            "> ![引脚][pins]\n>\n"
            "> [pins]:\n>   ../../assets/boards/pins.svg#top\n\n"
            "[原始源码](https://example.org/repo.pdf)\n\n"
            "普通文本](../../assets/boards/pins.svg#top)\n\n"
            "    [示例](../../assets/boards/pins.svg#top)\n\n"
            "`[示例](../../assets/boards/pins.svg#top)`"
        )
        note = lint.Note(Path("wiki/topics/embedded/demo.md"), {}, body)
        corpus = indexes.corpus_body(note, {})
        self.assertEqual(corpus, body.replace(
            "../../assets/boards/参考 (v2).pdf", "./wiki-assets/boards/%E5%8F%82%E8%80%83%20%28v2%29.pdf",
        ).replace(
            ">   ../../assets/boards/pins.svg#top", ">   <./wiki-assets/boards/pins.svg#top>",
        ))

    def test_timestamp_reuse_includes_added_fields(self):
        stamp = "2026-11-24T03:04:05Z"
        item = {"evidence_links": [{"label": "启动代码"}], "diagrams": [{"title": "启动流程"}]}
        data = [{"projects": [item]}, {"nodes": [], "edges": []}, {}]
        self.assertIsNone(indexes.reuse_timestamp(data))
        for path, payload in zip(indexes.JSON_PATHS, data, strict=True):
            self.write(path, indexes.json_text({"generated_at": stamp, **payload}))
        self.assertEqual(indexes.reuse_timestamp(data), stamp)
        for field, key in (("evidence_links", "label"), ("diagrams", "title")):
            with self.subTest(field=field), patch.dict(item[field][0], {key: "修改后"}):
                self.assertIsNone(indexes.reuse_timestamp(data))

    def test_full_corpus_keeps_reference_definitions_local_to_each_note(self):
        notes = {}
        for name, body in {
            "uart": "[串口][SRC] 和 [src][]，保留未解析的 [spi-only]。\n\n"
                    "> ![图][src]\n>\n> [src]: <https://example.org/uart.c> \"串口\"\n\n"
                    "[SRC]: https://example.org/ignored.c\n\n"
                    "`[src]`",
            "spi": "[src] 和 [spi-only]\n\n[src]: https://example.org/spi.c\n"
                   "[spi-only]: https://example.org/spi.h",
        }.items():
            notes[name] = lint.Note(Path(f"wiki/topics/{name}.md"), {
                "id": name, "type": "topic", "title": name, "description": name, "related_projects": [],
            }, body)
        full = indexes.build_text(notes)["llms-full.txt"]
        rendered = lint.MARKDOWN.render(full)
        self.assertEqual(re.findall(r'href="([^"]+)"', rendered), [
            "https://example.org/uart.c", "https://example.org/uart.c",
            "https://example.org/spi.c", "https://example.org/spi.h",
        ])
        self.assertIn('<img src="https://example.org/uart.c" alt="图" title="串口" />', rendered)
        self.assertIn("保留未解析的 [spi-only]", rendered)
        self.assertIn("<code>[src]</code>", rendered)

    def test_corpus_scopes_references_inside_image_alt_text(self):
        body = (
            "> ![ [接线][manual] ][diagram]\n"
            "> ![ [手册][manual] ](/image.png)\n\n"
            "[manual]: /manual\n[diagram]: /diagram.svg"
        )
        original = lint.MARKDOWN.render(body)
        self.assertIn('alt=" 接线 "', original)
        self.assertIn('alt=" 手册 "', original)
        scoped = indexes.scope_corpus_references(body, "kb-ref-demo")
        self.assertEqual(lint.MARKDOWN.render(scoped), original)

    def test_extract_evidence_preserves_labels_heading_and_fixed_refs(self):
        repo = "https://github.com/Owner/Demo"
        base = f"{repo}/blob/{SHA}/src"
        external = f"https://github.com/other/external/tree/{NEW_SHA}"
        body = (
            f"<{external}/directory.c>\n\n"
            f"## **接口** · `USART1`\n\n"
            f"<!-- {base}/comment.c\n## 隐藏标题\n-->\n\n"
            f"[`接收`驱动](<{base}/name\\(v2\\)%20test.c#L4-L8>)\n\n"
            f"`{base}/inline.c`\n\n"
            f"``示例\n{base}/multiline.c``\n\n"
            f"    {base}/indented.c\n\n"
            f"```md\n{base}/fenced.c\n```\n\n"
            f"{repo}/blob/main/src/not-pinned.c\n"
            f"{repo}/blob/{SHA}a/src/invalid-ref.c\n\n"
            f"### 接口 · USART1\n\n{base}/main.H#L20\n"
        )
        body += "\n".join(f"{base}/config{suffix}" for suffix in (
            ".md", ".uvprojx", ".ioc", ".py", ".s", ".syscfg", ".ccsproject", ".cproject",
        ))
        body += f"\n{repo}/tree/{SHA}/src/directory.h\nhttps://github.com/other/unverified/blob/{SHA}/external.c\n"
        note = lint.Note(Path("wiki/projects/demo.md"), {"title": "示例"}, body)
        first, second = lint.extract_evidence_links(note, {"owner/demo": "demo"})
        self.assertEqual(first, {
            "url": f"{base}/name(v2)%20test.c#L4-L8", "repo": "Owner/Demo", "project_id": "demo", "kind": "blob",
            "commit": SHA, "path": "src/name(v2) test.c", "label": "接收驱动", "section": "接口 · USART1",
            "section_slug": "接口--usart1", "language": "c", "file_kind": "source", "start_line": 4, "end_line": 8,
        })
        self.assertEqual(second["label"], "main.H")
        self.assertEqual(second["section_slug"], "接口--usart1-1")
        self.assertEqual(second["file_kind"], "header")
        self.assertEqual((second["start_line"], second["end_line"]), (20, 20))

    def test_reference_evidence_uses_each_citing_section(self):
        base = f"https://github.com/owner/demo/blob/{SHA}/src"
        url = f"{base}/main.c?plain=1&foo=bar#L7-L10"
        note = lint.Note(Path("wiki/projects/demo.md"), {"title": "示例"}, (
            f"## First\n\n[`first`][src] and [src][]\n\n"
            f"## Second\n\n> [second][SRC]\n> [src]\n\n"
            f"## Definitions\n\n[SRC]:\n  <{url}>\n"
            f"[src]: {base}/duplicate.c\n"
            f"[unused]: {base}/unused.c\n"
        ))
        links = lint.extract_evidence_links(note, {"owner/demo": "demo"})
        self.assertEqual([(link["section_slug"], link["label"]) for link in links], [
            ("first", "first"), ("first", "src"), ("second", "second"), ("second", "src"),
        ])
        self.assertEqual([(link["url"], link["path"], link["start_line"], link["end_line"]) for link in links], [
            (url, "src/main.c", 7, 10),
        ] * 4)
        self.assertEqual(list(lint.check_source_links(note, {"owner/demo": ("demo", SHA)}, {
            "demo": ({"src/main.c", "src/duplicate.c", "src/unused.c"}, set()),
        })), [])

    def test_extract_diagrams_uses_visible_headings_and_top_level_fences(self):
        note = lint.Note(Path("wiki/projects/demo.md"), {"title": "文档标题"}, (
            "```mermaid\nsequenceDiagram\n    A->>B: start\n```\n\n"
            "## 重复\n\n"
            "<!--\n### 隐藏\n```mermaid\nflowchart TD\n```\n-->\n\n"
            "> ### 引用标题\n> ```mermaid\n> graph BT\n> ```\n\n"
            "    ```mermaid\n    flowchart RL\n    ```\n\n"
            "- 列表\n\n  ```mermaid\n  flowchart TB\n  ```\n\n"
            "~~~mermaid\n%% 说明\n\ngraph LR; A --> B\n~~~\n\n"
            "### 重复-1\n\n"
            "### 重复\n\n"
            "```mermaid\nstateDiagram-v2\n[*] --> Idle\n```\n"
        ))
        self.assertEqual(lint.extract_diagrams(note), [
            {"index": 1, "diagram_type": "sequenceDiagram", "title": "文档标题", "source": "sequenceDiagram\n    A->>B: start"},
            {"index": 2, "diagram_type": "flowchart", "direction": "LR", "title": "重复", "section_slug": "重复",
             "source": "%% 说明\n\ngraph LR; A --> B"},
            {"index": 3, "diagram_type": "stateDiagram-v2", "title": "重复", "section_slug": "重复-2",
             "source": "stateDiagram-v2\n[*] --> Idle"},
        ])

    def test_recent_updates_sort_by_date_then_type_then_id(self):
        entries = [
            ("2026-11-24", "adr", "b"), ("2026-11-24", "adr", "a"),
            ("2026-11-24", "troubleshooting", "t"), ("2026-11-25", "project", "p"),
        ]
        items = [dict(zip(("updated", "type", "id"), entry)) for entry in entries]
        self.assertEqual([item["id"] for item in sorted(items, key=indexes.recent_update_key)], ["p", "t", "a", "b"])


class SyncTests(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.remote = {
            "nameWithOwner": "owner/demo", "defaultBranchRef": {"name": "main"},
            "url": "https://github.com/owner/demo", "description": "", "isFork": False, "isArchived": False,
            "primaryLanguage": {"name": "C"}, "stargazerCount": 0,
        }
        self.repos = {"owner/demo": self.remote}
        self.item = {"repo": "owner/demo", "tier": "core", "synced_commit": SHA, "snapshot_commit": SHA}
        self.registry = {"owner": "owner", "repos": {"demo": self.item}}
        self.head = {"sha": SHA, "commit": {"tree": {"sha": NEW_SHA}, "committer": {"date": "2026-11-24"}}}
        self.enterContext(patch.object(sync, "head", return_value=self.head))

    def test_source_sync_clears_stale_blob_metadata_without_a_sources_directory(self):
        sync.write_registry(self.registry)
        self.write("raw/snapshots/demo/readme.md", "README")
        self.write("raw/snapshots/demo/tree.txt", "old.c\n")
        info = {"repo": "owner/demo", "commit": SHA}
        for args in (["--all"], ["demo", "--force"]):
            with self.subTest(args=args):
                meta = self.write("raw/snapshots/demo/meta.json", json.dumps({
                    **info, "source_blobs": {"old.c": NEW_SHA},
                }))
                with (patch.object(sync, "gh", return_value={"private": False, "visibility": "public"}) as gh,
                      patch.object(sys, "argv", ["sync_github.py", "--sync-sources", *args]),
                      contextlib.redirect_stdout(io.StringIO())):
                    self.assertEqual(sync.main(), 0)
                gh.assert_called_once_with("api", "repos/owner/demo", "--jq", "{private, visibility}")
                self.assertEqual(json.loads(meta.read_text(encoding="utf-8")), info)
                self.assertFalse(meta.with_name("sources").exists())

    def test_pinned_source_sync_keeps_bytes_and_rolls_back_on_download_failure(self):
        self.item.update(available=True, visibility="public", publish_policy="public")
        sync.write_registry(self.registry)
        self.write("raw/snapshots/demo/meta.json", json.dumps({"commit": SHA, "repo": "owner/demo"}))
        self.write("raw/snapshots/demo/readme.md", "README")
        self.write("raw/snapshots/demo/tree.txt", "src\nsrc/one file.c\nsrc/two.H\n")
        paths = {"src/one file.c": b"int one;\r\n", "src/two.H": b"#define TWO 2\n"}
        self.write(lint.SOURCE_ANCHORS_PATH, json.dumps([{"project_id": "demo", "path": path} for path in paths]))
        entries = {path: {"type": "blob", "mode": "100644", "sha": lint.git_blob_sha(raw)} for path, raw in paths.items()}
        raw_response = [*paths.values()]
        directory = self.root / "raw/snapshots/demo"

        def current_files():
            return {path.relative_to(directory): path.read_bytes() for path in directory.rglob("*") if path.is_file()}

        def github(*args, **kwargs):
            endpoint = args[1]
            if endpoint == "repos/owner/demo":
                return {"private": False, "visibility": "public"}
            if endpoint == f"repos/owner/demo/git/commits/{SHA}":
                return {"sha": SHA, "tree": {"sha": NEW_SHA}}
            self.assertIn(endpoint, {
                f"repos/owner/demo/contents/src/one%20file.c?ref={SHA}", f"repos/owner/demo/contents/src/two.H?ref={SHA}",
            })
            self.assertEqual(args[2:], ("-H", "Accept: application/vnd.github.raw+json"))
            self.assertTrue(kwargs["raw"])
            response = raw_response.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        with (patch.object(sync, "gh", side_effect=github), patch.object(sync, "tree_entries", return_value=entries) as tree,
              patch.object(sys, "argv", ["sync_github.py", "--sync-sources", "--all"]),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(sync.main(), 0)
            before = current_files()
            for path, raw in paths.items():
                self.assertEqual(before[Path("sources") / path], raw)
            self.assertEqual(sync.main(), 0)
            tree.assert_called_once()
            extra = self.write("raw/snapshots/demo/sources/extra/unused.c", "int unused;")
            self.assertEqual(sync.main(), 0)
            self.assertFalse(extra.exists())
            self.assertEqual(current_files(), before)
            self.assertEqual(raw_response, [])
            self.assertEqual(tree.call_count, 2)
            secret = b"ghp_" + b"x" * 30
            for failure, reason in ((secret, "疑似凭据"), (sync.GitHubError("下载失败"), "下载失败")):
                with self.subTest(reason=reason):
                    raw_response[:] = [paths["src/one file.c"], failure]
                    with self.assertRaisesRegex(ValueError, reason):
                        sync.sync_pinned_sources("demo", self.item, sorted(paths), force=True)
                    self.assertEqual(current_files(), before)
            with patch.dict(entries["src/two.H"], {"mode": "120000"}):
                raw_response[:] = [paths["src/one file.c"]]
                with self.assertRaisesRegex(ValueError, "禁止符号链接"):
                    sync.sync_pinned_sources("demo", self.item, sorted(paths), force=True)
                self.assertEqual(current_files(), before)
            sync.sync_pinned_sources("demo", self.item, ())
            self.assertFalse((directory / "sources").exists())
            self.assertNotIn("source_blobs", json.loads((directory / "meta.json").read_bytes()))

    def test_new_snapshot_replaces_old_source_cache_and_keeps_content_sha(self):
        self.write("raw/snapshots/demo/sources/stale.c", "int stale;\n")
        sync.write_registry(self.registry)
        self.head["sha"] = NEW_SHA
        raw = b"int replacement;\r\n"
        entries = {"next.c": {"type": "blob", "mode": "100644", "sha": lint.git_blob_sha(raw)}}
        with (patch.object(sync, "tree_entries", return_value=entries),
              patch.object(sync, "download_readme", return_value="# README"),
              patch.object(sync, "gh", return_value=raw) as gh, contextlib.redirect_stdout(io.StringIO())):
            sync.sync_one("demo", self.item, self.remote, registry=self.registry, source_paths=["next.c"])
        gh.assert_called_once_with(
            "api", f"repos/owner/demo/contents/next.c?ref={NEW_SHA}", "-H", "Accept: application/vnd.github.raw+json", raw=True,
        )
        directory = self.root / "raw/snapshots/demo"
        self.assertFalse((directory / "sources/stale.c").exists())
        self.assertEqual((directory / "sources/next.c").read_bytes(), raw)
        saved = lint.load_yaml(sync.REGISTRY)["repos"]["demo"]
        self.assertEqual((saved["snapshot_commit"], saved["synced_commit"]), (NEW_SHA, SHA))

    def test_discovery_keeps_knowledge_base_in_inventory_as_ignored(self):
        repo = {**self.remote, "nameWithOwner": "Mangta517/Knowledge-Base", "diskUsage": 300,
                "primaryLanguage": {"name": "Python"}, "pushedAt": "2026-11-27T00:00:00Z"}
        repos = {"mangta517/knowledge-base": repo}
        registry = sync.discovered({"repos": {}}, "Mangta517", repos)
        item = registry["repos"]["knowledge-base"]
        self.assertTrue(item["available"])
        self.assertEqual(item["tier"], "ignore")
        self.assertIsNone(item["snapshot_commit"])
        self.assertEqual(list(sync.drift_rows(registry, repos))[0]["status"], "ignored")

    def test_check_public_queries_only_published_sources_and_fails_closed(self):
        self.registry["repos"]["ignored"] = {"repo": "owner/ignored", "tier": "ignore"}
        sync.write_registry(self.registry)
        before = sync.REGISTRY.read_bytes()
        project = lint.Note(Path("wiki/projects/demo.md"), {
            "repo": "Owner/Demo", "type": "project", "draft": False,
        }, "")
        draft = lint.Note(Path("wiki/projects/draft.md"), {
            "repo": "owner/draft", "type": "project", "draft": True,
        }, "")
        with (patch.object(sync, "load_notes", side_effect=lambda: ({"demo": project, "draft": draft}, [])),
              patch.object(sync, "gh", side_effect=[
                  {"private": False, "visibility": "public"}, {"private": True, "visibility": "private"},
                  sync.GitHubError("GitHub HTTP 404 (api)", 404),
              ]) as gh,
              patch.object(sys, "argv", ["sync_github.py", "--check-public"]),
              contextlib.redirect_stdout(io.StringIO()),
              contextlib.redirect_stderr(io.StringIO()) as errors):
            self.assertEqual(sync.main(), 0)
            self.assertEqual(sync.main(), 1)
            self.assertEqual(sync.main(), 1)
        self.assertEqual([call.args[1] for call in gh.call_args_list], ["repos/owner/demo"] * 3)
        self.assertIn("owner/demo: 源仓当前不是公开仓库", errors.getvalue())
        self.assertIn("owner/demo: GitHub HTTP 404", errors.getvalue())
        self.assertEqual(sync.REGISTRY.read_bytes(), before)
        self.assertFalse((self.root / ".snapshot-sync.lock").exists())

    def test_failed_snapshot_update_preserves_old_files_and_registry(self):
        sync.write_registry(self.registry)
        before = {
            self.write(f"raw/snapshots/demo/{name}", f"旧版 {name}"): f"旧版 {name}"
            for name in lint.SNAPSHOT_FILES
        }
        registry_before = sync.REGISTRY.read_bytes()
        self.head["sha"] = NEW_SHA
        write_text = sync.write_text
        replace = Path.replace

        def fail_write(path, content):
            if path.name == "readme.md":
                self.assertTrue((path.parent / "tree.txt").exists())
                raise OSError("README 写入失败")
            write_text(path, content)

        def fail_swap(path, destination):
            if destination.name == "demo" and not path.name.endswith(".previous"):
                raise OSError("快照目录替换失败")
            return replace(path, destination)

        with (patch.object(sync, "tree_paths", return_value=["main.c"]),
              patch.object(sync, "download_readme", return_value="# README")):
            with patch.object(sync, "write_text", side_effect=fail_write):
                with self.assertRaisesRegex(OSError, "README 写入失败"):
                    sync.sync_one("demo", self.item, self.remote, registry=self.registry)
            self.assertEqual({path: path.read_text(encoding="utf-8") for path in before}, before)

            with patch.object(Path, "replace", fail_swap):
                with self.assertRaisesRegex(OSError, "快照目录替换失败"):
                    sync.sync_one("demo", self.item, self.remote, registry=self.registry)
            self.assertEqual({path: path.read_text(encoding="utf-8") for path in before}, before)

            with patch.object(sync, "write_registry", side_effect=OSError("登记写入失败")):
                with self.assertRaisesRegex(OSError, "登记写入失败"):
                    sync.sync_one("demo", self.item, self.remote, registry=self.registry)
        self.assertEqual({path: path.read_text(encoding="utf-8") for path in before}, before)
        self.assertEqual(sync.REGISTRY.read_bytes(), registry_before)
        self.assertEqual(self.item["snapshot_commit"], SHA)
        self.assertEqual([path.name for path in (self.root / "raw/snapshots").iterdir()], ["demo"])

    def test_incremental_sync_skips_complete_snapshot_and_repairs_missing_file(self):
        for name in lint.SNAPSHOT_FILES:
            self.write(f"raw/snapshots/demo/{name}", json.dumps({"commit": SHA}))
        with (patch.object(sync, "tree_paths", return_value=["main.c"]) as tree,
              patch.object(sync, "download_readme", return_value="# README") as readme,
              contextlib.redirect_stdout(io.StringIO())):
            sync.sync_one("demo", self.item, self.remote)
            tree.assert_not_called()
            readme.assert_not_called()
            sync.sync_one("demo", self.item, self.remote, force=True)
            tree.assert_called_once()
            readme.assert_called_once()
            (self.root / "raw/snapshots/demo/readme.md").unlink()
            sync.sync_one("demo", self.item, self.remote)
            self.assertEqual(tree.call_count, 2)
            self.assertEqual(readme.call_count, 2)
            self.assertEqual(self.item["synced_commit"], SHA)

    def test_incremental_sync_repairs_stale_or_invalid_snapshot_metadata(self):
        self.write("raw/snapshots/demo/readme.md", "old")
        self.write("raw/snapshots/demo/tree.txt", "old.c\n")
        for content in (json.dumps({"commit": NEW_SHA}), "[]", "{"):
            with (
                self.subTest(content=content),
                patch.object(sync, "tree_paths", return_value=["main.c"]),
                patch.object(sync, "download_readme", return_value="# README"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                meta = self.write("raw/snapshots/demo/meta.json", content)
                sync.sync_one("demo", self.item, self.remote)
                self.assertEqual(json.loads(meta.read_bytes())["commit"], SHA)
                self.assertEqual(self.item["synced_commit"], SHA)

    def test_batch_sync_persists_only_changed_snapshot_sha(self):
        sync.write_registry(self.registry)
        for name in lint.SNAPSHOT_FILES:
            self.write(f"raw/snapshots/demo/{name}", json.dumps({"commit": SHA}))
        with (patch.object(sync, "inventory", return_value=("owner", self.repos)),
              patch.object(sync, "tree_paths", return_value=["main.c"]) as tree,
              patch.object(sync, "download_readme", return_value="# README"),
              patch.object(sync, "write_registry", wraps=sync.write_registry) as write_registry,
              patch.object(sys, "argv", ["sync_github.py", "--sync", "--all"]),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(sync.main(), 0)
            write_registry.assert_not_called()
            tree.assert_not_called()
            self.head["sha"] = NEW_SHA
            self.assertEqual(sync.main(), 0)
            write_registry.assert_called_once()
            tree.assert_called_once()
        saved = lint.load_yaml(sync.REGISTRY)["repos"]["demo"]
        self.assertEqual(saved["snapshot_commit"], NEW_SHA)
        self.assertEqual(saved["synced_commit"], SHA)

    def test_drift_table_and_json_report_three_states(self):
        self.assertEqual(list(sync.drift_rows(self.registry, self.repos))[0]["status"], "up_to_date")
        self.head["sha"] = NEW_SHA
        self.assertEqual(list(sync.drift_rows(self.registry, self.repos))[0]["status"], "snapshot_outdated")
        self.item["snapshot_commit"] = NEW_SHA
        with contextlib.redirect_stdout(io.StringIO()) as output:
            sync.drift(self.registry, self.repos, as_json=True)
        self.assertEqual(json.loads(output.getvalue()), [{
            "id": "demo", "repo": "owner/demo", "synced_commit": SHA,
            "snapshot_commit": NEW_SHA, "remote_head": NEW_SHA, "status": "content_outdated",
        }])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            sync.drift(self.registry, self.repos)
        self.assertIn("知识档案 SHA\t快照 SHA\t远端 HEAD", output.getvalue())
        self.assertIn("快照已更新，待刷新档案", output.getvalue())


class CurrentRepositoryTests(unittest.TestCase):
    def test_published_contract_and_offline_checks(self):
        notes, errors = lint.load_notes()
        self.assertEqual(errors, [])
        registry = lint.load_yaml(ROOT / "registry.yaml")
        self.assertEqual(lint.check_content(notes, registry), ([], []))
        self.assertEqual(list(lint.scan_secrets()), [])

        published = {key: notes[key] for key in sorted(notes) if notes[key].meta["draft"] is False}
        tracks, route_errors = lint.load_reading_tracks(notes)
        self.assertEqual(route_errors, [])
        presets, backdrop_errors = lint.load_backdrop_presets()
        self.assertEqual(backdrop_errors, [])
        _, trees = lint.check_registry(notes, registry["repos"])
        anchors, anchor_errors = lint.load_source_anchors(notes, registry["repos"], trees)
        self.assertEqual(anchor_errors, [])
        catalog, graph, stats = indexes.build_data(published, registry["owner"], tracks, presets, anchors)
        self.assertIsNotNone(indexes.reuse_timestamp((catalog, graph, stats)))
        self.assertEqual(set(catalog), {
            "owner", "projects", "topics", "adrs", "troubleshooting", "synthesis", "link_map", "reading_tracks", "backdrop_presets",
            "source_anchors",
        })
        self.assertEqual(catalog["source_anchors"], anchors)
        self.assertGreaterEqual(len(anchors), 28)
        for guide_id in ("peripheral-bus-and-storage-drivers", "sensor-display-and-actuator-drivers"):
            covered_projects = {
                anchor["project_id"]
                for anchor in anchors if anchor["category"] == "外设驱动"
                for ref in anchor["related_docs"] if ref["id"] == guide_id and ref.get("section_slug")
            }
            self.assertEqual(covered_projects, set(published[guide_id].meta["related_projects"]), guide_id)
        self.assertEqual({anchor["project_id"] for anchor in anchors}, {
            "bootloader", "flight", "iwip", "mspm0g3507", "watch",
        })
        self.assertEqual(stats["counts"]["total_source_anchors"], len(anchors))
        self.assertEqual(stats["counts"]["total_source_lines"], sum(len(anchor["code"].split("\n")) for anchor in anchors))
        self.assertEqual(catalog["reading_tracks"], tracks)
        self.assertEqual(catalog["backdrop_presets"], presets)
        self.assertEqual(catalog["link_map"], {key: note.route for key, note in published.items()})
        self.assertTrue(all(route == route.lower() for route in catalog["link_map"].values()))
        self.assertEqual(set(graph), {"nodes", "edges"})
        self.assertEqual(set(stats), {
            "counts", "by_tier", "by_domain", "by_tech_stack", "by_language", "by_evidence_repo", "by_diagram_type", "recent_updates",
            "by_backdrop_motif", "by_anchor_category",
        })
        self.assertEqual(sum(repo["count"] for repo in stats["by_evidence_repo"].values()), stats["counts"]["total_evidence_links"])
        self.assertEqual(sum(stats["by_diagram_type"].values()), stats["counts"]["total_mermaids"])
        self.assertEqual({node["id"]: node["route"] for node in graph["nodes"]}, catalog["link_map"])
        for node in graph["nodes"]:
            self.assertEqual(set(node), {"id", "title", "type", "route", "group", "degree"})
        for edge in graph["edges"]:
            self.assertEqual(set(edge), {"source", "target", "kind"})
            self.assertIn(edge["target"], published)
            self.assertIn(edge["source"], published)

        motifs = Counter()
        registered_repos = {project["repo"].casefold(): project["id"] for project in catalog["projects"]}
        for kind, (directory, _) in lint.SECTIONS.items():
            for item in catalog[lint.OUTPUT_KEYS.get(kind, directory)]:
                note = published[item["id"]]
                backdrop = item["backdrop"]
                self.assertEqual(set(backdrop), {"motif", "tone"})
                self.assertIn(backdrop["motif"], lint.BACKDROP_MOTIFS)
                self.assertIn(backdrop["tone"], lint.BACKDROP_TONES)
                motifs[backdrop["motif"]] += 1
                for key in set(lint.COMMON + lint.FIELDS[kind]) - {"draft"}:
                    self.assertEqual(item[key], note.meta[key])
                for key in lint.VISUAL_FIELDS.get(kind, ()):
                    self.assertEqual(key in item, key in note.meta)
                    if key in note.meta:
                        self.assertEqual(item[key], note.meta[key])
                self.assertEqual(item["source_path"], note.path.as_posix())
                self.assertEqual(item["route"], note.route)
                for key in ("reading_minutes", "mermaid_count", "table_count", "evidence_count", "word_count"):
                    self.assertIs(type(item[key]), int)
                self.assertIs(type(item["has_human_notes"]), bool)
                self.assertEqual(len(item["evidence_links"]), item["evidence_count"])
                self.assertEqual(item["evidence_links"], lint.extract_evidence_links(note, registered_repos))
                self.assertEqual(len(item["diagrams"]), item["mermaid_count"])
                self.assertEqual([code.strip() for code in lint.mermaid_blocks(note.body)], [entry["source"] for entry in item["diagrams"]])
        self.assertEqual(stats["by_backdrop_motif"], dict(motifs))
        self.assertEqual(sum(motifs.values()), stats["counts"]["total_notes"])
        for project in catalog["projects"]:
            self.assertEqual(project["related_troubleshooting"], sorted(
                issue["id"] for issue in catalog["troubleshooting"] if project["id"] in issue["related_projects"]
            ))

        text = indexes.build_text(published)
        self.assertEqual(text["llms-full.txt"].count("\n来源：wiki/"), len(published))
        self.assertIn("[知识库全文](./llms-full.txt)", text["llms.txt"])
        self.assertIn("[结构化目录](./data/catalog.json)", text["llms.txt"])
        for note in published.values():
            self.assertIn(f"({indexes.public_link(note)})", text["llms.txt"])
            self.assertIn(f"来源：{note.path.as_posix()}\n", text["llms-full.txt"])
