extends GutTest
## A GUT test (runs when addons/gut is installed).

const Items = preload("res://scripts/items.gd")


func test_sword_bonus() -> void:
	assert_eq(Items.bonus("sword"), 2)


func test_unknown_item_is_zero() -> void:
	assert_eq(Items.bonus("nothing"), 0)
