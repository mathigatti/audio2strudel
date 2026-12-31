# Use cases

Things to build with the code that audio2strudel writes. None of them is part of the package.

- `camera/`: an interactive piece. A slider or a camera (movement, or how much of the picture people fill) picks the scene and changes the tempo and the filter.

```bash
python -m audio2strudel.riff song.mp3 -o out
python examples/use-cases/camera/build.py out/ready.js --engine path/to/@strudel/web/dist -o camera.html
```
