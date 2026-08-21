package app

var DefaultTimeout int = 30

const MaxUsers = 1000

func Clamp(value int, min int, max int) int {
	if value < min {
		return min
	}
	if value > max {
		return max
	}
	return value
}
