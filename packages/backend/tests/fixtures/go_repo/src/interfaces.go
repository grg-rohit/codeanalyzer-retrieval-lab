package app

type Speaker interface {
	Speak() string
}

type Validator interface {
	Validate() bool
}
