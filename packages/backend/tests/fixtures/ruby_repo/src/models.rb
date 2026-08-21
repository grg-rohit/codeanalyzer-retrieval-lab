require_relative "./validators"

class User
  include Validators

  @@instance_count = 0

  def initialize(name, email)
    @name = name
    @email = email
    @@instance_count += 1
  end

  def valid_email?
    validate_email(@email)
  end

  def self.count
    @@instance_count
  end
end

class Post
  def initialize(title, author)
    @title = title
    @author = author
  end

  def summary
    @title
  end
end

class Comment < Post
  def initialize(title, author, parent_post)
    super(title, author)
    @parent_post = parent_post
  end
end
