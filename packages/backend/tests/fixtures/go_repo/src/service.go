package app

import (
	"fmt"
)

func CreateUser(name string, email string) *User {
	user := &User{Name: name, Email: email}
	LogEvent("user_created")
	return user
}

func LogEvent(name string) {
	fmt.Println(name)
}
