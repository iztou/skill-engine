import unittest

from skill_engine.framework_scope import refine


class FrameworkScopeTests(unittest.TestCase):
    def test_framework_and_topic_tours_have_different_scopes(self):
        self.assertEqual(refine("给新成员讲讲 Pixi.js 8 这个框架总体能做什么。", set()), {"pixijs"})
        self.assertEqual(refine("Give a tour of PixiJS and how assets and events fit together.",
                                {"pixijs-events", "pixijs-assets"}), {"pixijs"})
        self.assertEqual(refine("Give an overview of the PixiJS scene graph.",
                                {"pixijs", "pixijs-scene-core-concepts"}), {"pixijs-scene-core-concepts"})
        self.assertEqual(refine("Give a tour of PixiJS and implement a separate asset loader.",
                                {"pixijs-assets"}), {"pixijs", "pixijs-assets"})

    def test_pipeline_is_about_rendering_unless_drawing_is_requested(self):
        core, draw = "pixijs-core-concepts", "pixijs-scene-graphics"
        query = "Explain how the PixiJS frame pipeline reaches the graphics backend."
        self.assertEqual(refine(query, {draw}), {core})
        self.assertEqual(refine(query + " Also draw a circle with Graphics.", {draw}), {core, draw})
        self.assertEqual(refine("How can I profile the PixiJS rendering pipeline for slow draws?",
                                {"pixijs-performance"}), {"pixijs-performance"})

    def test_bitmap_text_can_change_every_frame_without_timing_work(self):
        text, ticker, assets = "pixijs-scene-text", "pixijs-ticker", "pixijs-assets"
        query = "PixiJS 用已有字形图集显示位图文字，每帧改变数值，保持小数点对齐。"
        self.assertEqual(refine(query, {text, ticker, assets}), {text})
        self.assertEqual(refine(query + "再给 Ticker 调整回调顺序，另预载地图资源包。",
                                {text, ticker, assets}), {text, ticker, assets})

    def test_pointer_can_be_a_display_object(self):
        container, events = "pixijs-scene-container", "pixijs-events"
        query = "PixiJS 把钟面和指针编组，以轴点为旋转中心。"
        self.assertEqual(refine(query, {events}), {container})
        self.assertEqual(refine(query + "还要支持鼠标拖动指针。", {events}), {container, events})

    def test_runtime_requires_runtime_evidence(self):
        runtime = "pixijs-environments"
        for query, focus in [
            ("In PixiJS, attach an HTML input to a display node.", "pixijs-scene-dom-container"),
            ("In PixiJS, profile the effect of culling offscreen objects.", "pixijs-performance"),
        ]:
            with self.subTest(query=query):
                self.assertEqual(refine(query, {runtime, focus}), {focus})
                self.assertEqual(refine(query + " Also set up a worker with OffscreenCanvas.",
                                        {runtime, focus}), {runtime, focus})

    def test_router_view_lifecycle_is_distinct_from_testing(self):
        router, tests = "vue-router-best-practices", "vue-testing-best-practices"
        query = "Vue Router should update the route params without remounting the editor."
        self.assertEqual(refine(query, {router, tests, "pinia"}), {router, "pinia"})
        self.assertEqual(refine(query + " Add tests with Vue Test Utils.", {router, tests}), {router, tests})
        self.assertEqual(refine("用 RouterView 挂载表单，加离开守卫。", {router, tests}), {router})
        self.assertEqual(refine("Watch $route.params after app.mount() in Vue Router.",
                                {router, tests}), {router})

    def test_project_and_version_need_transition_evidence(self):
        self.assertEqual(refine("从空目录建一个 PixiJS 的网页工程。", set()), {"pixijs-create"})
        self.assertEqual(refine("Port my PixiJS 7 editor to version 8.", set()), {"pixijs-migration-v8"})
        self.assertEqual(refine("Our PixiJS 8 editor uses a bitmap font.", set()), {"pixijs-scene-text"})
        self.assertEqual(refine("Show a PixiJS Application with autoStart off.", set()), {"pixijs-application"})
        self.assertEqual(refine("Start an unrelated project in an empty directory.", set()), set())

    def test_names_and_original_candidates_are_preserved(self):
        found = {"pixijs-scene-graphics", "pixijs-core-concepts"}
        for prefix in ("$pixijs-scene-graphics", "Use pixijs-scene-graphics"):
            result = refine(prefix + " to explain the PixiJS render pipeline.", found)
            self.assertEqual(result, found)
            self.assertIsNot(result, found)
