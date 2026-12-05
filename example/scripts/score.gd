extends Node
## Autoload: the running score.

signal changed(total: int)

var total := 0


func add(points: int) -> void:
	total += points
	changed.emit(total)
