package app

type User struct {
	Name  string
	Email string
}

type Post struct {
	Title  string
	Author *User
}

func (u *User) IsValidEmail() bool {
	return len(u.Email) > 0
}

func (p *Post) Summary() string {
	return p.Title
}
