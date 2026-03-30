---
name: testing
description: Generate and execute tests — creates test cases, runs test suites, shows coverage. Use when user asks to test something, run tests, or fix failed tests.
---

# Testing

## Sub-commands

```
/test                - Run all tests
/test [file/feature] - Generate tests for specific target
/test coverage       - Show test coverage report
/test watch          - Run tests in watch mode
```

## Generate Tests

### Step 1: Analyze
- Identify functions and methods
- Find edge cases
- Detect dependencies to mock

### Step 2: Generate
- Happy path tests
- Error cases
- Edge cases
- Integration tests (if needed)

### Step 3: Write
- Use project's test framework (Jest, Vitest, pytest, etc.)
- Follow existing test patterns
- Mock external dependencies

## Test Patterns

### Unit Test Structure (TypeScript/JS)

```typescript
describe('AuthService', () => {
  describe('login', () => {
    it('should return token for valid credentials', async () => {
      // Arrange
      const credentials = { email: 'test@test.com', password: 'pass123' };

      // Act
      const result = await authService.login(credentials);

      // Assert
      expect(result.token).toBeDefined();
    });

    it('should throw for invalid password', async () => {
      // Arrange
      const credentials = { email: 'test@test.com', password: 'wrong' };

      // Act & Assert
      await expect(authService.login(credentials)).rejects.toThrow('Invalid credentials');
    });
  });
});
```

### Python (pytest)

```python
def test_calculate_total():
    # Arrange
    items = [{"price": 10}, {"price": 20}]

    # Act
    result = calculate_total(items)

    # Assert
    assert result == 30
```

## Key Principles

- **Test behavior, not implementation**
- **One assertion per test** (when practical)
- **Descriptive test names**
- **Arrange-Act-Assert pattern**
- **Mock external dependencies**

## Output Format

### Test Generation

```markdown
## Tests: [Target]

### Test Plan
| Test Case | Type | Coverage |
|-----------|------|----------|
| Should create user | Unit | Happy path |
| Should reject invalid email | Unit | Validation |
| Should handle db error | Unit | Error case |

### Generated Tests
`tests/[file].test.ts`
[Code block]
```

### Test Execution

```
Running tests...
✅ auth.test.ts (5 passed)
❌ order.test.ts (2 passed, 1 failed)
  ✗ should calculate total with discount
    Expected: 90
    Received: 100
Total: 15 tests (14 passed, 1 failed)
```
