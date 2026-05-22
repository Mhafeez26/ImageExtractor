# Image Extractor from Video

A Python-based system that extracts frames (images) from a video using a provided video file or video URL. The system processes the video frame by frame and saves selected frames as images.

---

## Features
- Extract frames from video files
- Supports video URL input (if configured)
- Custom frame rate extraction
- Saves images in sequential order
- Lightweight and fast processing

---

## Tech Stack
- Python
- OpenCV
- NumPy

---

## How It Works
1. Load video from file or URL
2. Read video frames using OpenCV
3. Extract frames based on interval or FPS
4. Save frames as image files in output folder

---

## Installation

pip install opencv-python numpy

---

## Usage

python app.py

---

## Output
Extracted images will be stored in an output directory with sequential naming.

---

## Author
Muhammad Hafeez