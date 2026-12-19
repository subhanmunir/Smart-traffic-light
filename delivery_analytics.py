clear = [25, 30, 42, -5, 35, 28]
rain = [45, 55, 0, 38, 62, 48]

for weather, times in [("Clear", clear), ("Rainy", rain)]:
    valid = 0
    invalid = 0
    late = 0
    total = 0

    print(weather, "weather")
    for minutes in times:
        if minutes <= 0 or minutes > 120:
            print("Invalid reading:", minutes)
            invalid += 1
        else:
            valid += 1
            total += minutes
            if minutes > 40:
                late += 1

    print("Invalid count:", invalid)
    if valid > 0:
        print(f"Average: {total / valid:.2f} minutes")
        print(f"Late deliveries: {late / valid * 100:.2f}%")
    else:
        print("No valid deliveries.")
    print()
