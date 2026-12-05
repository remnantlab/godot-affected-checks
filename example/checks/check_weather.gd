extends GodotCheck

const Weather = preload("res://scripts/weather.gd")


func run() -> void:
	var w: Node = Weather.new()
	add_child(w)
	expect_near(w.rain_chance(7), 0.5, "summer rains half the time")
	expect_near(w.rain_chance(1), 0.2, "winter is drier")

