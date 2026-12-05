extends GodotCheck


func run() -> void:
	var e := Enemy.new()
	expect(not e.hit(1), "survives one hit")
	var before: int = Score.total
	expect(e.hit(5), "dies to a big hit")
	expect_eq(Score.total - before, Enemy.BASE_POINTS, "death scores BASE_POINTS")
