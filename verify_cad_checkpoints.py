"""Load original CAD checkpoints and evaluate existing held-out features; no training."""
import gc
import json
from pathlib import Path
from time import perf_counter
import joblib
import numpy as np
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score

ROOT=Path(__file__).resolve().parent
MODELS=[('purdue_68class_extra_trees_final.joblib','purdue_test_features.joblib'),
        ('purdue_68class_model.joblib','purdue_test_features.joblib'),
        ('purdue_b_extra_trees_validation.joblib','purdue_b_test_features.joblib'),
        ('purdue_b_random_forest_validation.joblib','purdue_b_test_features.joblib')]
rows=[]
for name,features in MODELS:
    start=perf_counter()
    try:
        model=joblib.load(ROOT/'trained_models'/name)
        data=joblib.load(ROOT/'trained_models'/features)
        model.n_jobs=1
        prediction=model.predict(data['X'])
        result={'model':name,'loaded':True,'samples':len(data['y']),'classes':len(model.classes_),
            'accuracy':accuracy_score(data['y'],prediction),
            'balanced_accuracy':balanced_accuracy_score(data['y'],prediction),
            'macro_f1':f1_score(data['y'],prediction,average='macro',zero_division=0),
            'elapsed_seconds':perf_counter()-start,'scope':'CAD geometry only. Existing test feature cache and split provenance not independently audited; not photograph accuracy.'}
        del model,data,prediction;gc.collect()
    except Exception as error: result={'model':name,'loaded':False,'error':str(error)}
    rows.append(result);print(json.dumps(result),flush=True)
    (ROOT/'outputs/acceptance_audit/cad_checkpoint_evaluation.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
