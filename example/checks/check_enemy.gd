extends GodotCheck


func run() -> void:
	var e := Enemy.new()
	expect(not e.hit(1), "survives one hit")
	var before: int = Score.total
	expect(e.hit(5), "dies to a big hit")
	expect_eq(Score.total - before, Enemy.BASE_POINTS, "death scores BASE_POINTS")
	# The same rule as a table anyone can edit: one hit of this much, on a fresh enemy.
	for row in table("res://checks/enemy_hits.tsv"):
		expect_eq(Enemy.new().hit(row.damage), row.dies, "a hit of %d kills: %s" % [row.damage, row.dies])
	# What a fresh enemy looks like; a change shows up as a diff against the saved copy.
	expect_snapshot({"hp": Enemy.new().hp, "points": Enemy.BASE_POINTS}, "fresh_enemy")
