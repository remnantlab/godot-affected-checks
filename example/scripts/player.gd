extends Node2D
## Attacks enemies. Uses Enemy by class_name, items by path.

const Items = preload("res://scripts/items.gd")

var damage := 1


func attack(target: Enemy) -> bool:
	return target.hit(damage + Items.bonus("sword"))


func _on_score_changed(total: int) -> void:
	print("score: %d" % total)
