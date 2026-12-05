extends RefCounted
## Item bonuses, read from a JSON file named by a literal path.

const DATA := "res://data/items.json"


static func bonus(item: String) -> int:
	var table: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(DATA))
	return int(table.get(item, 0))
