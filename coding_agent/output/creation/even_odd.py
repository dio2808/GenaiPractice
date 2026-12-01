def is_even(n: int) -> bool:
    """Return True if n is even, False if odd."""
    return n % 2 == 0


def main():
    try:
        num = int(input("Enter an integer: "))
    except ValueError:
        print("That's not a valid integer.")
        return

    if is_even(num):
        print(f"{num} is even.")
    else:
        print(f"{num} is odd.")


if __name__ == "__main__":
    main()
