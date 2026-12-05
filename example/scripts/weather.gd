extends Node
## Nothing else uses this: a change here reaches only its own check.

func rain_chance(month: int) -> float:
	return 0.5 if month in [6, 7, 8] else 0.2
