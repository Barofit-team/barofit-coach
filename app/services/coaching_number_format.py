def format_coaching_number(value: int | float) -> str:
    """Format coaching values without changing raw data."""
    return f"{value:.1f}".removesuffix(".0")
