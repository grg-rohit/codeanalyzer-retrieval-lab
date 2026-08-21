module Utils
  def self.clamp(value, min, max)
    return min if value < min
    return max if value > max

    value
  end
end
