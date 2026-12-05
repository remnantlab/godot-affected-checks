extends GodotCheck


func run() -> void:
	var player: Node = await spawn("res://scenes/main.tscn")
	var e := Enemy.new()
	expect(player.attack(e), "a sword hit (1 + 2) kills a 3 hp enemy")
