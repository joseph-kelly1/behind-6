import numpy as np
from vball import court,stats
from clip_maker.segmenter import detect_rallies
from clip_maker.tracker import Detection

def test_endline_calibration():
    H=court.cv2.getPerspectiveTransform(np.float32([[0,0],[0,9],[18,9],[18,0]]),np.float32([[100,950],[1720,950],[1250,240],[570,240]]))
    pts=[[0,0],[9,4.5],[18,9],[16,7.5]]
    np.testing.assert_allclose(court.to_court(H,court.to_image(H,pts)),pts,atol=0.0001)
def test_short_serve():
    frames=[Detection(i,100.,100.,0.99) for i in range(60)]
    assert len(detect_rallies(frames,30))==0
    assert len(detect_rallies(frames,30,min_duration_sec=1.0))==1
def test_incomplete_rally_can_be_mistaken_for_ace():
    rallies=[stats.Rally(1,0,10,'a',1)]
    assert stats.outcomes([stats.Tag('serve',1,'serve','a',8)],rallies)[0].outcome=='ace'
    assert stats.outcomes([stats.Tag('serve',1,'serve','a',8,'in_play')],rallies)[0].outcome=='in_play'
