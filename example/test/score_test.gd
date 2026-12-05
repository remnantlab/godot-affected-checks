extends GdUnitTestSuite
## A gdUnit4 test (runs when addons/gdUnit4 is installed).

const ScoreScript = preload("res://scripts/score.gd")


func test_add_sums() -> void:
	var score: Node = auto_free(ScoreScript.new())
	score.add(3)
	score.add(4)
	assert_int(score.total).is_equal(7)
