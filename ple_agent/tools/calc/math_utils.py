#Importing numpy
import numpy as np

def solve_linear_system(A, b):
    #Validating input
    try:
        A = np.array(A, dtype=float)
        b = np.array(b, dtype=float)
    except (ValueError, TypeError):
        raise ValueError("A and b must contain only numeric values")

    if A.ndim != 2 or A.shape[0] != A.shape[1]:
        raise ValueError("A must be a square 2D matrix.")
    if b.ndim not in (1, 2) or b.shape[0] != A.shape[0]:
        raise ValueError("b must have the same number of rows as A.")
    if not (np.all(np.isfinite(A)) and np.all(np.isfinite(b))):
        raise ValueError("A and b must contain only finite values.")

    try:
        return np.linalg.solve(A, b)
    except np.linalg.LinAlgError as e:
        raise ValueError(f"Unable to solve the system: {e}")

def main():
    A = [[2, 1], [1, 3]]
    b = [5, 7]
    try:
        print(solve_linear_system(A, b))
    except ValueError as e:
        print(e)

if __name__ == "__main__":
    main()