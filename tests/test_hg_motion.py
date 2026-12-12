"""Exercise native motion mathematically and through real Qt controls."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from test_hg_gui import QApplication, FakeService
if QApplication:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import hg_motion as m
    from hg_gui import DownloaderWindow
    from hg_widgets import ProgressPill


@unittest.skipUnless(QApplication, "requires PySide6")
class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.app.setProperty("reduceMotion", False)
        self.addCleanup(self.app.setProperty,"reduceMotion",None)

    def test_analytic_solution_is_independent_of_step_size(self):
        for spec in [m.PRESS,m.SWAP,m.PANEL,m.LAYOUT,m.MOUSE,m.GLIDE,m.MORPH,(100,20,1)]:
            x,v = 3,17
            for _ in range(60):
                x,v = m.spring(spec,.005,x,22,v)
            y,dy = m.spring(spec,.3,3,22,17)
            self.assertAlmostEqual(x,y,places=9)
            self.assertAlmostEqual(v,dy,places=9)
            self.assertAlmostEqual(m.spring(spec,3,3,22)[0],22,places=7)

    def test_continuous_velocity_and_glide_no_overshoot(self):
        x,v = m.spring(m.LAYOUT,.08,0,1)
        y,dy = m.spring(m.LAYOUT,0,x,0,v)
        self.assertAlmostEqual(x,y)
        self.assertAlmostEqual(v,dy)
        samples = [m.spring(m.GLIDE,i/1000,0,1)[0] for i in range(1000)]
        self.assertEqual(samples,sorted(samples))
        self.assertLessEqual(max(samples),1.)

    def test_bezier_and_duration(self):
        for curve in (m.IN_OUT,m.IN,m.OUT,m.DRAWER):
            self.assertEqual(m.bezier(curve,0.),0.)
            self.assertEqual(m.bezier(curve,1.),1.)
        self.assertAlmostEqual(m.bezier((0,0,1,1),.4),.4,places=4)
        self.assertTrue(abs(1-m.spring(m.MORPH,.5,0,1)[0])<.0011)

    def test_official_download_fold_trajectory(self):
        # Chrome 158, beui.dev/micro-interactions/download-button, 16 ms steps.
        widths = [179.78125,155.0625,128.59375,105.09375,86.140625,71.75,61.28125,53.921875,48.890625,45.53125,43.359375,41.984375,41.125,40.609375,40.296875,40.140625,40.046875,40,40,40,40,40,40,40,40,40,40,40,40,40,40,40,40,40,40]
        for i,width in enumerate(widths,1):
            predicted = m.spring(m.SWAP,.016*i,192,40)[0]
            self.assertAlmostEqual(predicted,width,delta=2.)

    def test_retarget_and_hide_stop_loop(self):
        pill = ProgressPill()
        self.addCleanup(pill.close)
        pill.show()
        pill.sync("downloading",.3)
        QTest.qWait(55)
        self.assertGreater(pill.fill,0.)
        old = m.clock().tracks[pill]["fill"][2]
        pill.sync("downloading",.9)
        self.assertEqual(m.clock().tracks[pill]["fill"][2],old)
        pill.hide()
        QTest.qWait(55)
        self.assertNotIn(pill,m.clock().tracks)
        self.assertEqual(pill.fill,.9)

    def test_reduced_motion_and_publish_only_success(self):
        self.app.setProperty("reduceMotion",True)
        pill = ProgressPill()
        self.addCleanup(pill.close)
        pill.show()
        for phase in ("downloading","merging","verifying","download_failed"):
            pill.sync(phase,1.)
            self.assertEqual((pill.fill,pill.fold,pill.draw),(1.,0.,0.))
            if phase in ("merging","verifying"):
                self.assertNotIn("%",pill.caption(1.))
        pill.sync("succeeded",1.)
        self.assertEqual((pill.fold,pill.draw),(1.,1.))
        self.assertFalse(m.clock().tracks.get(pill))

    def test_desktop_layout_shortcuts_and_hidden_tasks(self):
        self.app.setProperty("reduceMotion",True)
        window = DownloaderWindow(FakeService)
        self.addCleanup(window.deleteLater)
        window.show()
        window.activateWindow()
        QTest.qWait(80)
        page = window.stack.currentWidget()
        self.assertTrue(page._source.isVisible())
        for w,h,width in [(1440,900,256),(1120,760,256),(960,640,256),(720,540,68),(390,370,0)]:
            window.resize(w,h)
            QTest.qWait(40)
            self.assertEqual(window.stage.x(),width)
            self.assertLessEqual(page._composer.width(),760)
            self.assertGreaterEqual(page._resolve.height(),44)
            self.assertGreaterEqual(window.toggle.width(),36)
            self.assertLessEqual(window.stage.width(),w)
        QTest.keyClick(window,Qt.Key_B,Qt.ControlModifier)
        self.assertTrue(window.drawer)
        self.assertEqual(window.rail.width(),288)
        QTest.keyClick(window,Qt.Key_Escape)
        self.assertFalse(window.drawer)
        QTest.keyClick(window,Qt.Key_N,Qt.ControlModifier)
        self.assertEqual(window.stack.count(),2)
        self.assertFalse(page.isVisible())
        QTest.keyClick(window,Qt.Key_W,Qt.ControlModifier)
        QTest.qWait(40)
        self.assertIs(window.stack.currentWidget(),page)
        window.close()

    def test_cancel_dialog_escape_and_confirm_exit(self):
        self.app.setProperty("reduceMotion",True)
        window = DownloaderWindow(FakeService)
        self.addCleanup(window.deleteLater)
        window.show()
        page = window.stack.currentWidget()
        page._source.setPlainText("https://novelquickapp.com/s/Example/")
        page._resolve_link()
        QTest.qWait(40)
        page._cancel.click()
        QTest.keyClick(page._cancel_prompt,Qt.Key_Escape)
        self.assertEqual(page._phase,"resolving")
        self.assertEqual(len(page._service.calls),1)
        window.close()
        window._exit_dialog.confirm.click()
        self.assertEqual(page._service.calls[-1],("cancel",))
        page._service.finish("cancelled","cancelled")
        QTest.qWait(60)
        self.assertFalse(window.isVisible())
