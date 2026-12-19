import numpy as np


def check_finite_values(*arrays):
    """Convert inputs to float arrays and ensure every value is finite.
    Returns the converted arrays (a single array if only one was passed)."""
    converted = []
    for arr in arrays:
        try:
            arr = np.array(arr, dtype=float)
        except (ValueError, TypeError):
            raise ValueError("Inputs must be numeric and rectangular.")
        if not np.all(np.isfinite(arr)):
            raise ValueError("Inputs must contain only finite values.")
        converted.append(arr)
    return converted[0] if len(converted) == 1 else converted


def solve_linear_system(A, b):
    A, b = check_finite_values(A, b)
    if A.ndim != 2 or A.shape[0] != A.shape[1]:
        raise ValueError("A must be a square 2D matrix.")
    
    if b.ndim not in (1, 2) or b.shape[0] != A.shape[0]:
        raise ValueError("b must have the same number of rows as A.")
    
    try:
        return np.linalg.solve(A, b)
    except np.linalg.LinAlgError as e:
        raise ValueError(f"Unable to solve the system: {e}")


def calculate_vector_sum(*vectors):
    if len(vectors) < 2:
        raise ValueError("Provide at least two vectors.")
    
    arrays = [check_finite_values(v) for v in vectors]
    if any(v.ndim != 1 for v in arrays):
        raise ValueError("Each vector must be 1D.")
    
    if len({v.shape for v in arrays}) != 1:
        raise ValueError("All vectors must have the same length.")
    return np.sum(arrays, axis=0)


def calculate_vector_magnitude(v):
    v = check_finite_values(v)
    if v.ndim != 1:
        raise ValueError("v must be a 1D vector.")
    return float(np.linalg.norm(v))


def calculate_residual(A, x, b):
    """Residual r = b - A @ x. Returns (r, ||r||)."""
    A, x, b = check_finite_values(A, x, b)

    if A.ndim != 2:
        raise ValueError("A must be a 2D matrix.")
    
    if x.shape[0] != A.shape[1] or b.shape[0] != A.shape[0]:
        raise ValueError("Dimensions of A, x and b do not match.")
    
    r = b - A @ x
    return r, float(np.linalg.norm(r))


def calculate_area_and_volume(a, b, c):
    """Area of the parallelogram spanned by a and b, and volume of the
    parallelepiped spanned by a, b and c (all 3D vectors)."""
    a, b, c = check_finite_values(a, b, c)

    if not (a.shape == b.shape == c.shape == (3,)):
        raise ValueError("a, b and c must be 3D vectors.")
    
    area = float(np.linalg.norm(np.cross(a, b)))
    volume = float(abs(np.dot(a, np.cross(b, c))))
    return area, volume


def main():
    A = [[2, 1], [1, 3]]
    b = [5, 7]
    
    try:
        x = solve_linear_system(A, b)
        print("Solution:", x)
        print("Residual:", calculate_residual(A, x, b))
        print("Sum:", calculate_vector_sum([1, 2, 3], [4, 5, 6]))
        print("Magnitude:", calculate_vector_magnitude([3, 4]))
        print("Area, volume:", calculate_area_and_volume([1, 0, 0], [0, 2, 0], [0, 0, 3]))
    except ValueError as e:
        print(e)


if __name__ == "__main__":
    main()