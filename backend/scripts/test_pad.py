import cv2
from backend.src.services.pad import predict_pad
img = cv2.imread("path/to/sample_face.jpg")
res = predict_pad(img)
print(res)
