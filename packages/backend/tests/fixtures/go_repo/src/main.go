package app

import (
	"os"
)

func main() {
	user := CreateUser("Alice", "alice@example.com")
	LogEvent(user.Name)
	os.Exit(0)
}
