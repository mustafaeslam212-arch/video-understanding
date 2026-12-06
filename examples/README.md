# Example
```
python3 ~/.claude/skills/video-understanding/tests/fixtures/make_fixtures.py ./demo_inputs   # (run with the skill venv python)
VU="python3 ~/.claude/skills/video-understanding/scripts/vu.py"
$VU init demo_inputs/lecture.mp4 demo_inputs/lecture.srt demo_inputs/slides.pdf --output ./vu --name demo
$VU run ./vu/demo
cp -r ~/.claude/skills/video-understanding/examples/demo_analysis/* ./vu/demo/analysis/   # stands in for Claude's analysis
$VU validate ./vu/demo && $VU build ./vu/demo
```
