class_name Enemy
extends RefCounted
## An enemy worth points when it dies. Calls into the Score autoload.

const BASE_POINTS := 10

var hp := 3


func hit(damage: int) -> bool:
	hp -= damage
	if hp <= 0:
		Score.add(BASE_POINTS)
		return true
	return false
