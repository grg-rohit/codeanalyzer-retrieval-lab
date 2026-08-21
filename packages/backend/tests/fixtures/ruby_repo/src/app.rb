require_relative "./services"

class App
  def run
    service = UserService.build
    service.create_user("Alice", "alice@example.com")
  end
end
