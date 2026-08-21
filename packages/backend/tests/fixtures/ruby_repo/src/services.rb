require "json"
require_relative "./models"

class UserService
  def initialize
    @users = []
  end

  def create_user(name, email)
    user = User.new(name, email)
    @users.push(user)
    log_event("user_created")
    user
  end

  def log_event(name)
    puts name
  end

  def self.build
    UserService.new
  end
end
