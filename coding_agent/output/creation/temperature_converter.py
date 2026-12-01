def celsius_to_fahrenheit(c: float) -> float:
    """Convert Celsius to Fahrenheit."""
    return c * 9 / 5 + 32


def fahrenheit_to_celsius(f: float) -> float:
    """Convert Fahrenheit to Celsius."""
    return (f - 32) * 5 / 9


def main():
    choice = input("Convert (1) Celsius to Fahrenheit or (2) Fahrenheit to Celsius? Enter 1 or 2: ").strip()
    if choice not in ("1", "2"):
        print("Please enter 1 or 2.")
        return

    try:
        value = float(input("Enter the temperature: "))
    except ValueError:
        print("That's not a valid number.")
        return

    if choice == "1":
        print(f"{value}°C = {celsius_to_fahrenheit(value):.2f}°F")
    else:
        print(f"{value}°F = {fahrenheit_to_celsius(value):.2f}°C")


if __name__ == "__main__":
    main()
