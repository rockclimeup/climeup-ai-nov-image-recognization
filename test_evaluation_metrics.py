"""Check metric denominators and one-to-one detection matching."""
import unittest
from evaluate_real_photos import match_boxes, calculate_metrics

class MetricTests(unittest.TestCase):
    def test_duplicate_prediction_is_false_positive(self):
        objects=[{"label":"Bolt","box":[0,0,20,20],"type_verified":True}]
        detections=[{"box":[0,0,20,20]},{"box":[1,1,21,21]}]
        matches=match_boxes(objects,detections)
        result=calculate_metrics([{"objects":objects,"detections":detections,"matches":matches,
            "crop_predictions":["Bolt"],"detection_predictions":["Bolt","Bolt"]}])
        self.assertEqual(result["detection_precision"],0.5)
        self.assertEqual(result["detection_recall"],1)

    def test_missed_object_remains_in_end_to_end_denominator(self):
        objects=[{"label":"Bolt","box":[0,0,20,20],"type_verified":True}]
        result=calculate_metrics([{"objects":objects,"detections":[],"matches":[],
            "crop_predictions":["Bolt"],"detection_predictions":[]}])
        self.assertEqual(result["family_crop_accuracy"],1)
        self.assertEqual(result["end_to_end_correct_family_recall"],0)
        self.assertEqual(result["false_negatives"],1)

if __name__=="__main__":unittest.main()
