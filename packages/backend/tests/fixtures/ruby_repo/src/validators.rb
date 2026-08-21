module Validators
  def validate_email(email)
    email.include?("@")
  end

  def validate_length(value, min, max)
    value.length >= min && value.length <= max
  end
end
