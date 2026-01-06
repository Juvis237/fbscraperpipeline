import faiss
import os
from config import BASE_DIR, FAISS_PATH

ALT_DIR = "/home/juvis237/mysite/"
FAISS_INDEX_PATH = "faiss_listings_index.idx"
path = os.path.join(ALT_DIR, FAISS_INDEX_PATH)
print("the path to the faiss is", path)
index = faiss.read_index(FAISS_PATH)

print("✅ FAISS index loaded")
print("Wrapper type:", type(index))
print("ntotal:", index.ntotal)
print("d:", index.d)

# Unwrap if IDMap
base = index.index if isinstance(index, faiss.IndexIDMap) else index

print("Underlying type:", type(base))
print("metric_type:", base.metric_type)
print("METRIC_INNER_PRODUCT:", faiss.METRIC_INNER_PRODUCT)
print("METRIC_L2:", faiss.METRIC_L2)

if base.metric_type == faiss.METRIC_INNER_PRODUCT:
    print("✅ Underlying metric = INNER_PRODUCT (IP) → normalize embeddings = YES")
elif base.metric_type == faiss.METRIC_L2:
    print("✅ Underlying metric = L2 → normalize embeddings = usually NO")
else:
    print("⚠️ Underlying metric =", base.metric_type)
